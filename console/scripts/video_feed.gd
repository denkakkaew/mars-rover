extends Node
## The console's video source (step SV.2, docs/single-screen-plan.md). Owns all video
## transport, the way rover_link.gd owns the rover link: UI code reads `texture`, `state`
## and `fps` and never touches the socket.
##
## The source is an MJPEG stream over HTTP, by default the detector's re-served view on
## loopback (`detect_stream.py --no-window --serve 8767`). Any MJPEG URL works, so the mast
## camera (step 3.1) can feed the same panel later. VIDEO_URL overrides the default.
##
## **Nothing here may stall the main thread** (risk R1). rover_link.gd repeats the held
## drive command from its _process, so a frame spent blocked on a socket or a JPEG decode
## is a frame the 150 ms repeat is late. Every socket read and every decode runs on a
## worker thread; the main thread only takes the newest finished Image under a mutex and
## uploads it to the GPU.
##
## **A frozen frame never looks live.** No new frame for STALE_MSEC and the state says so,
## so the panel can dim the picture and label it. The video is the operator's only view of
## the arena once the detector's own window is gone, and a picture that has stopped while
## the rover has not is how a rover meets the glass.

enum State { OFFLINE, CONNECTING, LIVE, STALE }

const DEFAULT_URL := "http://127.0.0.1:8767/stream"

## No new frame for this long and the picture is stale. The detector runs at ~15 fps, so
## this is about fifteen missed frames.
const STALE_MSEC := 1000

## How long between connection attempts while the source is down.
const RETRY_MSEC := 1000

## A connect that has not completed in this long has failed.
const CONNECT_TIMEOUT_MSEC := 1500

## No byte at all for this long and the connection is presumed dead (a half-open TCP
## socket never reports closing). The detector writes a bare CRLF every second when it has
## no new frame, precisely so a quiet source is not mistaken for this.
const SILENT_DROP_MSEC := 3000

## A body this large with no complete JPEG in it is not an MJPEG stream we understand.
const MAX_BUFFER_BYTES := 4 * 1024 * 1024

## How long the worker sleeps when there is nothing to read. Short enough to add no
## noticeable latency at 15 fps, long enough not to spin a core.
const IDLE_SLEEP_MSEC := 4

signal state_changed(state: State)
## The texture object was replaced, which happens when the frame size changes. Between
## those, new frames update the same texture in place.
signal texture_changed(texture: Texture2D)

var url := DEFAULT_URL
var state: State = State.OFFLINE
## Frames shown per second, over the last second. 0 when not live.
var fps := 0.0
var texture: ImageTexture = null

# Owned by the worker thread, read by the main thread, always under _mutex.
var _mutex := Mutex.new()
var _quit := false
var _pending: Image = null
var _connected := false
var _last_error := ""

# Main thread only.
var _thread := Thread.new()
var _host := ""
var _port := 80
var _path := "/"
var _last_frame_msec := -1
var _frame_times: Array[int] = []
## When the current connection opened, or -1 while there is none.
var _open_msec := -1


func _ready() -> void:
	var env := OS.get_environment("VIDEO_URL")
	if env != "":
		url = env
	var parsed := _parse_url(url)
	if parsed.is_empty():
		push_warning("Video: cannot use %s (only http://host[:port]/path)" % url)
		set_process(false)
		return
	_host = parsed["host"]
	_port = parsed["port"]
	_path = parsed["path"]
	print("Video: watching %s" % url)
	_thread.start(_worker)


func is_live() -> bool:
	return state == State.LIVE


func state_name() -> String:
	return State.keys()[state]


## Why the source is down, for the panel to show. Empty when there is nothing to say.
func last_error() -> String:
	_mutex.lock()
	var text := _last_error
	_mutex.unlock()
	return text


func _process(_delta: float) -> void:
	_mutex.lock()
	var image := _pending
	_pending = null
	var connected := _connected
	_mutex.unlock()

	var now := Time.get_ticks_msec()
	if connected and _open_msec < 0:
		_open_msec = now
		_last_frame_msec = -1
	elif not connected:
		_open_msec = -1
	if image != null:
		_show(image)
		_last_frame_msec = now
		_frame_times.append(now)

	while not _frame_times.is_empty() and now - _frame_times[0] > 1000:
		_frame_times.pop_front()

	# OFFLINE covers the retries too: a refused connect fails in a millisecond, and
	# flicking to CONNECTING for it every second would only be noise.
	var next := State.OFFLINE
	if connected:
		if _last_frame_msec >= 0:
			next = State.LIVE if now - _last_frame_msec <= STALE_MSEC else State.STALE
		elif now - _open_msec <= STALE_MSEC:
			next = State.CONNECTING  # open, first frame not in yet
		else:
			next = State.STALE

	fps = 0.0
	if next == State.LIVE and _frame_times.size() >= 2:
		var span := _frame_times[-1] - _frame_times[0]
		if span > 0:
			fps = (_frame_times.size() - 1) * 1000.0 / span

	if next != state:
		state = next
		print("Video: %s" % state_name())
		if state == State.OFFLINE:
			# The last picture is not kept: OFFLINE says the source is gone, and a
			# leftover frame under that would still read as a view of the arena.
			_last_frame_msec = -1
			_frame_times.clear()
			texture = null
			texture_changed.emit(null)
		state_changed.emit(state)


## The GPU upload is the only per-frame video work on the main thread. Same size and
## format → update in place; anything else → a new texture.
func _show(image: Image) -> void:
	if texture != null and texture.get_size() == Vector2(image.get_size()) \
			and texture.get_format() == image.get_format():
		texture.update(image)
		return
	texture = ImageTexture.create_from_image(image)
	texture_changed.emit(texture)


func _exit_tree() -> void:
	if _thread.is_started():
		_mutex.lock()
		_quit = true
		_mutex.unlock()
		_thread.wait_to_finish()


## "http://host[:port]/path" → {host, port, path}, or {} if it is not one.
static func _parse_url(text: String) -> Dictionary:
	if not text.begins_with("http://"):
		return {}
	var rest := text.substr(7)
	var slash := rest.find("/")
	var authority := rest if slash < 0 else rest.substr(0, slash)
	var path := "/" if slash < 0 else rest.substr(slash)
	var host := authority
	var port := 80
	var colon := authority.rfind(":")
	if colon >= 0:
		host = authority.substr(0, colon)
		var port_text := authority.substr(colon + 1)
		if not port_text.is_valid_int():
			return {}
		port = port_text.to_int()
	if host == "" or port <= 0 or port > 65535:
		return {}
	return {"host": host, "port": port, "path": path}


# --- Worker thread ----------------------------------------------------------------------
#
# Everything below runs off the main thread. It touches shared state only under _mutex.

func _worker() -> void:
	while not _should_quit():
		var error := _session()
		_set_link(false, error)
		# Wait out the retry interval, still answering a quit promptly.
		var resume := Time.get_ticks_msec() + RETRY_MSEC
		while Time.get_ticks_msec() < resume and not _should_quit():
			OS.delay_msec(20)


## One connection, from connect to close. Returns why it ended.
func _session() -> String:
	var tcp := StreamPeerTCP.new()
	if tcp.connect_to_host(_host, _port) != OK:
		return "cannot connect to %s:%d" % [_host, _port]

	var deadline := Time.get_ticks_msec() + CONNECT_TIMEOUT_MSEC
	while true:
		if _should_quit():
			tcp.disconnect_from_host()
			return ""
		tcp.poll()
		var status := tcp.get_status()
		if status == StreamPeerTCP.STATUS_CONNECTED:
			break
		if status == StreamPeerTCP.STATUS_ERROR or status == StreamPeerTCP.STATUS_NONE:
			return "nothing listening on %s:%d" % [_host, _port]
		if Time.get_ticks_msec() > deadline:
			tcp.disconnect_from_host()
			return "connect timed out"
		OS.delay_msec(10)

	tcp.set_no_delay(true)
	var request := "GET %s HTTP/1.1\r\nHost: %s:%d\r\nConnection: close\r\n\r\n" % [
		_path, _host, _port]
	tcp.put_data(request.to_ascii_buffer())
	_set_link(true, "")

	var buffer := PackedByteArray()
	var headers_done := false
	var soi := -1          # where the JPEG being assembled starts, or -1
	var scan_from := 0     # where to resume looking for the next marker
	var last_byte_msec := Time.get_ticks_msec()

	while not _should_quit():
		tcp.poll()
		if tcp.get_status() != StreamPeerTCP.STATUS_CONNECTED:
			return "stream closed"
		var available := tcp.get_available_bytes()
		if available <= 0:
			if Time.get_ticks_msec() - last_byte_msec > SILENT_DROP_MSEC:
				tcp.disconnect_from_host()
				return "source silent"
			OS.delay_msec(IDLE_SLEEP_MSEC)
			continue
		var got: Array = tcp.get_partial_data(available)
		if got[0] != OK:
			return "read failed"
		last_byte_msec = Time.get_ticks_msec()
		buffer.append_array(got[1])

		if not headers_done:
			var end := _find_header_end(buffer)
			if end < 0:
				if buffer.size() > 16384:
					tcp.disconnect_from_host()
					return "not an HTTP response"
				continue
			var status_line := buffer.slice(0, buffer.find(13)).get_string_from_ascii()
			if status_line.split(" ").size() < 2 or status_line.split(" ")[1] != "200":
				tcp.disconnect_from_host()
				return "source answered: %s" % status_line
			buffer = buffer.slice(end)
			headers_done = true

		# Pull every complete JPEG out of the buffer and keep only the newest. A frame the
		# console has not shown yet is already out of date once a newer one is in, so a
		# slow decode skips frames rather than falling behind.
		#
		# Delimited by the JPEG markers, SOI (FF D8) to EOI (FF D9), rather than by part
		# headers, so it reads any MJPEG server. Inside entropy-coded data a literal FF is
		# always followed by 00, so FF D9 only appears as the real end. The exception is an
		# EXIF thumbnail, which carries its own SOI/EOI; neither the detector (OpenCV) nor
		# the esp32-camera driver writes one.
		var newest := PackedByteArray()
		while true:
			if soi < 0:
				soi = _find_marker(buffer, 0xD8, scan_from)
				if soi < 0:
					# Keep a trailing FF in case its D8 is in the next read.
					buffer = buffer.slice(maxi(0, buffer.size() - 1))
					scan_from = 0
					break
				scan_from = soi + 2
			var eoi := _find_marker(buffer, 0xD9, scan_from)
			if eoi < 0:
				scan_from = maxi(soi + 2, buffer.size() - 1)
				break
			newest = buffer.slice(soi, eoi + 2)
			buffer = buffer.slice(eoi + 2)
			soi = -1
			scan_from = 0

		if buffer.size() > MAX_BUFFER_BYTES:
			tcp.disconnect_from_host()
			return "no JPEG frames in the stream"

		if not newest.is_empty():
			var image := Image.new()
			if image.load_jpg_from_buffer(newest) == OK:
				_mutex.lock()
				_pending = image
				_mutex.unlock()

	tcp.disconnect_from_host()
	return ""


## Index of the first FF <marker> at or after `from`, or -1.
static func _find_marker(buffer: PackedByteArray, marker: int, from: int) -> int:
	var i := buffer.find(0xFF, from)
	while i >= 0 and i + 1 < buffer.size():
		if buffer[i + 1] == marker:
			return i
		i = buffer.find(0xFF, i + 1)
	return -1


## Index just past the blank line that ends the HTTP headers, or -1.
static func _find_header_end(buffer: PackedByteArray) -> int:
	var i := buffer.find(13)
	while i >= 0 and i + 3 < buffer.size():
		if buffer[i + 1] == 10 and buffer[i + 2] == 13 and buffer[i + 3] == 10:
			return i + 4
		i = buffer.find(13, i + 1)
	return -1


func _should_quit() -> bool:
	_mutex.lock()
	var quit := _quit
	_mutex.unlock()
	return quit


func _set_link(connected: bool, error: String) -> void:
	_mutex.lock()
	_connected = connected
	if error != "" or connected:
		_last_error = error
	_mutex.unlock()
