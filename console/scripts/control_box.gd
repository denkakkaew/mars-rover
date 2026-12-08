extends Node
## Listener for the physical joystick control box (step CB.2, docs/control-box.md).
##
## The box is an Arduino Nano on the operator's desk. Godot cannot open a serial port, so
## tools/control_box.py reads it and sends one UDP datagram per reading, ~50 a second:
##
##     {"v":1,"seq":1234,"drive":[0.0,0.62],"head":[-0.3,0.0]}
##
## `drive` is (steer, throttle) and `head` is (pan, tilt), each -1.0 .. 1.0, x positive
## right and y positive up — the same axes as VirtualJoystick.value, so the console can
## treat the box exactly as it treats an on-screen stick.
##
## This node only says where the sticks are. It never touches the rover link: the
## console decides what a stick position means, and every safety rule stays there.
##
## **Silence is a release.** If no valid datagram arrives for TIMEOUT_MSEC — bridge
## stopped, cable pulled, Nano hung — both sticks are reported as centred and the box as
## offline. UDP gives no disconnect, so the timeout is the only way to know.
##
## It binds to loopback unless CONTROL_BOX_BIND says otherwise: nothing off this machine
## has any business moving the rover.

const PROTOCOL_VERSION := 1
const DEFAULT_PORT := 8766
const DEFAULT_BIND := "127.0.0.1"

## The bridge sends every 20 ms, so this is fifteen missed datagrams. Long enough that
## a busy PC does not flicker the box offline, short enough that a pulled cable stops
## the rover well inside the rover's own 500 ms failsafe.
const TIMEOUT_MSEC := 300

## Every change of the drive stick, (steer, throttle). Also emitted once, whatever the
## value, on the first datagram after coming online, so the console always learns where
## the stick is when the box appears.
signal drive_changed(value: Vector2)
## Every change of the camera stick, (pan, tilt). Same first-datagram rule.
signal head_changed(value: Vector2)
## The box started or stopped reporting.
signal online_changed(online: bool)

var drive := Vector2.ZERO
var head := Vector2.ZERO

var _socket := PacketPeerUDP.new()
var _online := false
var _last_seq := -1
var _last_msec := 0


func _ready() -> void:
	var port := DEFAULT_PORT
	var port_env := OS.get_environment("CONTROL_BOX_PORT")
	if port_env.is_valid_int():
		port = port_env.to_int()
	var bind := OS.get_environment("CONTROL_BOX_BIND")
	if bind == "":
		bind = DEFAULT_BIND

	var err := _socket.bind(port, bind)
	if err != OK:
		# Not fatal: the console still drives from the screen and keyboard.
		push_warning("Control box: could not listen on %s:%d (error %d)" % [bind, port, err])
		set_process(false)
		return
	print("Control box: listening on udp://%s:%d" % [bind, port])


func is_online() -> bool:
	return _online


func _process(_delta: float) -> void:
	# Only the newest reading matters; anything older is already out of date.
	var latest: Dictionary = {}
	while _socket.get_available_packet_count() > 0:
		var parsed := _parse(_socket.get_packet())
		if not parsed.is_empty():
			latest = parsed

	var now := Time.get_ticks_msec()
	if not latest.is_empty():
		_last_msec = now
		_apply(latest)
	elif _online and now - _last_msec > TIMEOUT_MSEC:
		_go_offline()


## A datagram -> {seq, drive, head}, or {} when it is not one we can use. Strict on
## purpose: a malformed datagram is dropped, never read as a partial command.
func _parse(packet: PackedByteArray) -> Dictionary:
	var data: Variant = JSON.parse_string(packet.get_string_from_utf8())
	if typeof(data) != TYPE_DICTIONARY:
		return {}
	var d: Dictionary = data
	if typeof(d.get("v")) != TYPE_FLOAT or int(d["v"]) != PROTOCOL_VERSION:
		return {}
	if typeof(d.get("seq")) != TYPE_FLOAT:
		return {}
	var seq := int(d["seq"])
	# While online, an old or repeated datagram is ignored. A bridge restart begins again
	# at 1, but a restart takes longer than TIMEOUT_MSEC, so by then the box is offline
	# and any sequence number is accepted.
	if _online and seq <= _last_seq:
		return {}
	var drive_value: Variant = _axes(d.get("drive"))
	var head_value: Variant = _axes(d.get("head"))
	if drive_value == null or head_value == null:
		return {}
	_last_seq = seq
	return {"drive": drive_value, "head": head_value}


## [x, y] with both in -1.0 .. 1.0 -> Vector2, else null.
func _axes(value: Variant) -> Variant:
	if typeof(value) != TYPE_ARRAY:
		return null
	var a: Array = value
	if a.size() != 2:
		return null
	for v: Variant in a:
		if typeof(v) != TYPE_FLOAT or is_nan(v) or v < -1.0 or v > 1.0:
			return null
	return Vector2(a[0], a[1])


func _apply(reading: Dictionary) -> void:
	var new_drive: Vector2 = reading["drive"]
	var new_head: Vector2 = reading["head"]
	var first := not _online
	if first:
		_online = true
		print("Control box: online")
		online_changed.emit(true)
	if first or new_drive != drive:
		drive = new_drive
		drive_changed.emit(drive)
	if first or new_head != head:
		head = new_head
		head_changed.emit(head)


func _go_offline() -> void:
	_online = false
	print("Control box: offline")
	if drive != Vector2.ZERO:
		drive = Vector2.ZERO
		drive_changed.emit(drive)
	if head != Vector2.ZERO:
		head = Vector2.ZERO
		head_changed.emit(head)
	online_changed.emit(false)


func _exit_tree() -> void:
	_socket.close()
