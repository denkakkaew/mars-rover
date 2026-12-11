extends Node
## Listener for the physical joystick control box (steps CB.2 and CB.4b,
## docs/control-box.md).
##
## The box is an Arduino Nano on the operator's desk. Godot cannot open a serial port, so
## tools/control_box.py reads it and sends one UDP datagram per reading, ~50 a second:
##
##     {"v":2,"seq":1234,"drive":[0.0,0.62],"head":[-0.3,0.0],"buttons":["stop"]}
##
## `drive` is (steer, throttle) and `head` is (pan, tilt), each -1.0 .. 1.0, x positive
## right and y positive up — the same axes as VirtualJoystick.value, so the console can
## treat the box exactly as it treats an on-screen stick. `buttons` lists the buttons held
## right now (debounced by the bridge), empty at rest.
##
## This node only says where the sticks are and when a button is pressed. It never
## touches the rover link: the console decides what each means, and every safety rule
## stays there.
##
## **A button acts on the press, never the hold.** `button_pressed` fires when a name
## appears in the list, once; holding it does nothing more, and a second action needs a
## release and a fresh press. Levels, not events, are on the wire, so a lost datagram
## cannot leave a button stuck either way.
##
## **Silence is a release.** If no valid datagram arrives for TIMEOUT_MSEC — bridge
## stopped, cable pulled, Nano hung — both sticks are reported as centred, every button
## as let go (with no action), and the box as offline. UDP gives no disconnect, so the
## timeout is the only way to know.
##
## It binds to loopback unless CONTROL_BOX_BIND says otherwise: nothing off this machine
## has any business moving the rover.

## 2 since CB.4b, which added `buttons`. A v1 datagram (a CB.2 bridge) is dropped, so a
## bridge and console out of step leave the box OFF rather than half-working.
const PROTOCOL_VERSION := 2
## Every name the bridge may send. Anything else drops the datagram.
const BUTTONS: Array[String] = ["stop", "analyse", "speed", "centre"]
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
## A button went down: one of BUTTONS. Emitted on the press only. A button already held
## when the box comes online is not a press until it has been let go — except "stop",
## which fires at once, because a stop that was not needed costs nothing.
signal button_pressed(name: String)

var drive := Vector2.ZERO
var head := Vector2.ZERO
## The buttons held in the latest datagram.
var buttons: Array[String] = []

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
	var buttons_value: Variant = _buttons(d.get("buttons"))
	if drive_value == null or head_value == null or buttons_value == null:
		return {}
	_last_seq = seq
	return {"drive": drive_value, "head": head_value, "buttons": buttons_value}


## A list of distinct names from BUTTONS -> Array[String], else null.
func _buttons(value: Variant) -> Variant:
	if typeof(value) != TYPE_ARRAY:
		return null
	var held: Array[String] = []
	for v: Variant in value:
		if typeof(v) != TYPE_STRING or not BUTTONS.has(v) or held.has(v):
			return null
		held.append(v)
	return held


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
	var new_buttons: Array[String] = reading["buttons"]
	var first := not _online
	if first:
		_online = true
		print("Control box: online")
		online_changed.emit(true)

	var pressed: Array[String] = []
	for name in new_buttons:
		if not buttons.has(name) and (not first or name == "stop"):
			pressed.append(name)
	buttons = new_buttons

	# Presses go before the sticks, and `drive` is brought up to date before either, so a
	# STOP that arrives in the same datagram as a stick push already knows the stick is
	# over: the console latches it rather than letting it drive straight after the stop.
	var drive_moved := first or new_drive != drive
	var head_moved := first or new_head != head
	drive = new_drive
	head = new_head
	for name in pressed:
		print("Control box: %s pressed" % name.to_upper())
		button_pressed.emit(name)
	if drive_moved:
		drive_changed.emit(drive)
	if head_moved:
		head_changed.emit(head)


func _go_offline() -> void:
	_online = false
	print("Control box: offline")
	# Let go, with no action: a cable pulled mid-press is not a press or a release.
	buttons = []
	if drive != Vector2.ZERO:
		drive = Vector2.ZERO
		drive_changed.emit(drive)
	if head != Vector2.ZERO:
		head = Vector2.ZERO
		head_changed.emit(head)
	online_changed.emit(false)


func _exit_tree() -> void:
	_socket.close()
