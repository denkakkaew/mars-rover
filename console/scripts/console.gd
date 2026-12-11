extends Control
## Operator console root — telemetry strip, subsystem readiness, drive pad
## (plan/storyboard.md 5.1, Scene 1).
##
## The displayed state is deliberately more than the socket state: a console that is
## connected but hearing nothing, or talking to a rover of the wrong protocol version,
## must not look the same as one that is ready to drive. A dead console that still shows
## green is the failure this screen exists to prevent.
##
## Drive stick, plus the camera pan/tilt stick (2026-09-19). The pan/tilt stick lives in
## the panel the scene still calls MastPanel: the mast no longer moves, but the wire verb
## and capability kept the name `mast` (docs/protocol.md 3.4).
##
## Both are game-style thumbsticks (virtual_joystick.gd) rather than button grids, since
## the ui-improve branch: proportional throttle and proportional aim rate, one thumb each.

const DRIVE_SPEED := 1.0

## Steering demand at full press. There is no partial lock to ask for on this chassis
## (docs/protocol.md 3.2.1), so the pad asks for all of it and lets the rover round.
const STEER_DEMAND := 1.0

# --- Touch sizing ---------------------------------------------------------------------
#
# ASSUMPTION, to be revisited when step 0.4 picks the actual panel: a 15.6" 16:9
# touchscreen at 1920x1080. That gives a 13.60" x 7.65" active area and ~141 ppi.
#
# 15 mm is the smallest target an adult fingertip hits reliably without looking — and the
# operator will be looking at the camera monitors, not at the console. At 141 ppi that is
# 15 / 25.4 * 141 = 83 px. Every interactive control is audited against it at startup, so
# a bad layout reports itself instead of being discovered on the bench.
const ASSUMED_DIAGONAL_IN := 15.6
const ASSUMED_ASPECT := Vector2(16.0, 9.0)
const MIN_TOUCH_MM := 15.0

## 3S LiPo. Below LOW the operator should be finishing up; below CRITICAL the pack is
## into the region where cells start being damaged. Both are provisional until the
## divider is calibrated against a meter in step 1.7.
##
## ⚠️ **A 3S pack is no longer viable**: step 1.3 fitted a DRV8833, whose V_M maxes at
## 10.8 V against 3S's 12.6 V charged. docs/power-budget.md §3.3 recommends **2S**, which
## would make these 7.2 and 6.8. Not changed here because the pack is decision 1 at 0.3's
## review gate and has not been taken. When it is, these two move together with
## BATTERY_FULL_V / BATTERY_EMPTY_V in tools/fake_rover.py and BATTERY_DIVIDER_RATIO in
## firmware/include/config.h — four constants and one resistor pair, all or nothing.
const BATTERY_LOW_V := 11.1
const BATTERY_CRITICAL_V := 10.5

## Control-latency target, agreed at step S.7 and the number steps 1.8 and 3.3 are
## measured against. The 95th percentile is what matters, not the average: fine
## alignment in Scene 5 is ruined by the occasional 400 ms sample, not by the mean.
##
## Below the target, driving feels immediate. Between target and ceiling it is workable
## but no longer precise. The ceiling is half the rover's 500 ms command timeout — past
## that, ordinary jitter starts tripping the failsafe mid-drive, so it is a hard limit
## rather than a comfort one.
const RTT_TARGET_MS := 100
const RTT_CEILING_MS := 250

const COLOR_READY := Color("3ddc84")
const COLOR_WARN := Color("ffb300")
const COLOR_FAULT := Color("ff5252")
const COLOR_IDLE := Color("78909c")

## What the operator is shown. Wider than the link's own state because safe mode and
## stale telemetry are rover/link conditions the driver has to be able to tell apart.
enum Display { DISCONNECTED, CONNECTING, LINKED, SAFE_MODE, STALE, INCOMPATIBLE }

@onready var _link: Node = $RoverLink
@onready var _link_label: Label = $Margin/Layout/Telemetry/Strip/LinkLabel
@onready var _mode_label: Label = $Margin/Layout/Telemetry/Strip/ModeLabel
@onready var _battery_label: Label = $Margin/Layout/Telemetry/Strip/BatteryLabel
@onready var _rssi_label: Label = $Margin/Layout/Telemetry/Strip/RssiLabel
@onready var _rtt_label: Label = $Margin/Layout/Telemetry/Strip/RttLabel
@onready var _firmware_label: Label = $Margin/Layout/Readiness/Row/FirmwareLabel
@onready var _drive_panel: PanelContainer = $Margin/Layout/Main/LeftColumn/DrivePanel
@onready var _drive_stick: VirtualJoystick = $Margin/Layout/Main/LeftColumn/DrivePanel/Column/DriveStick
@onready var _stop_button: Button = $Margin/Layout/Main/LeftColumn/DrivePanel/Column/ActionRow/Stop
@onready var _speed_button: Button = $Margin/Layout/Main/LeftColumn/DrivePanel/Column/ActionRow/SpeedMode
@onready var _steering_label: Label = $Margin/Layout/Main/LeftColumn/DrivePanel/Column/SteeringLabel
@onready var _mast_panel: PanelContainer = $Margin/Layout/Main/LeftColumn/MastPanel
@onready var _head_stick: VirtualJoystick = $Margin/Layout/Main/LeftColumn/MastPanel/Column/HeadStick
@onready var _head_centre: Button = $Margin/Layout/Main/LeftColumn/MastPanel/Column/Row/MastCentre
@onready var _head_label: Label = $Margin/Layout/Main/LeftColumn/MastPanel/Column/Row/HeadAngles
@onready var _analysis_panel: PanelContainer = $Margin/Layout/Main/RightColumn/AnalysisPanel
## The detector's annotated view: inside the console since step SV.2, and the centre of
## the screen since SV.3 (docs/single-screen-plan.md).
@onready var _video_panel: PanelContainer = $Margin/Layout/Main/VideoPanel

## Scene 1 gates the mission on drive, pan/tilt and the rock detector all reporting green.
## The first two are rover capabilities from the handshake; the detector runs on this PC
## (vision/detect_stream.py) and is live while its snapshots keep arriving.
@onready var _chips := {
	"drive": $Margin/Layout/Readiness/Row/DriveChip,
	"mast": $Margin/Layout/Readiness/Row/MastChip,
}
@onready var _detector_chip: Label = $Margin/Layout/Readiness/Row/DetectorChip
@onready var _box_chip: Label = $Margin/Layout/Readiness/Row/ControlBoxChip
@onready var _video_chip: Label = $Margin/Layout/Readiness/Row/VideoChip

## What each chip is called on screen, where that differs from its `caps` token. The
## `mast` capability is the camera pan/tilt head now that the mast itself is fixed.
const CHIP_NAMES := {"mast": "PAN/TILT"}

# --- Camera pan/tilt head (docs/servo-wiring.md) ------------------------------------
#
# Hold-to-move: while the stick is deflected (or a key held) the commanded angle advances
# at up to HEAD_RATE_DEG_S, scaled by the deflection, and is sent every HEAD_SEND_SEC as
# an absolute angle (docs/protocol.md 3.4). A small push is a slow, fine aim. The servo holds
# wherever it was last told, so releasing needs no command to make it safe — unlike the
# drive, nothing has to be cut.

## Mirrors CAM_PAN_*/CAM_TILT_* in firmware/include/config.h. The rover clamps too, and
## both are required: without the console's clamp, holding PAN R past the limit would
## wind the commanded angle on while the head stood still, and PAN L would then do
## nothing until it had unwound. Change one, change both.
const HEAD_PAN_LIMITS := Vector2(-45.0, 45.0)
const HEAD_TILT_LIMITS := Vector2(-60.0, 45.0)

## Slow enough to follow on the monitor, fast enough to cross the whole pan travel in
## a little over two seconds.
const HEAD_RATE_DEG_S := 40.0

## Also what keeps the rover armed while the head moves: each frame refreshes the failsafe
## (docs/protocol.md 6.2), and 100 ms is well inside its 500 ms window.
const HEAD_SEND_SEC := 0.1

## After sending, ignore the rover's reported angle this long. Telemetry is broadcast
## every 500 ms, so a frame already in flight when the operator lets go would otherwise
## snap the console back to where the head was a moment ago.
const HEAD_ADOPT_AFTER_MS := 1000

## Key name -> direction, (pan, tilt). Positive pan is right, positive tilt is up — the
## same axes as VirtualJoystick.value, so the stick's value drops straight into the sum.
const HEAD_VECTORS := {
	"PanLeft": Vector2(-1.0, 0.0),
	"PanRight": Vector2(1.0, 0.0),
	"TiltUp": Vector2(0.0, 1.0),
	"TiltDown": Vector2(0.0, -1.0),
}

## W/A/S/D aim the head the way the arrow keys drive, and C centres it.
const KEY_TO_HEAD := {
	KEY_W: "TiltUp",
	KEY_S: "TiltDown",
	KEY_A: "PanLeft",
	KEY_D: "PanRight",
}
const KEY_HEAD_CENTRE := KEY_C

## The pose the console last commanded, (pan, tilt) in degrees.
var _head_pose := Vector2.ZERO
## Head buttons currently held, name -> direction. Same reasoning as `_held`.
var _head_held: Dictionary = {}
var _head_send_timer := 0.0
var _head_last_send_ms := -HEAD_ADOPT_AFTER_MS

## Entry in `_held` / `_head_held` for a thumbstick. It sits alongside keyboard entries,
## so a key and the stick sum exactly as two keys do.
const STICK := "Stick"

## Keyboard drive name -> (throttle, steer). Steer is negative-left, as on the wire. The
## drive stick contributes its own (throttle, steer) under STICK.
##
## **The two axes are separate, and inputs combine** (step S.15). FORWARD sets throttle
## and nothing else; LEFT sets steering and nothing else. Held together they make a
## turn, which on a steered chassis is the only kind of turn there is — under the old
## skid-steer pad, LEFT alone pivoted the rover on the spot, and that manoeuvre no longer
## exists. Summing held buttons rather than replacing on each press is what lets the
## operator hold FORWARD and tap LEFT, which is the normal way to drive this thing.
const DRIVE_VECTORS := {
	"Forward": Vector2(DRIVE_SPEED, 0.0),
	"Back": Vector2(-DRIVE_SPEED, 0.0),
	"Left": Vector2(0.0, -STEER_DEMAND),
	"Right": Vector2(0.0, STEER_DEMAND),
}

## The nudge buttons (FWD, BACK, ARC L, ARC R; step S.13) were taken off the screen on
## 2026-12-08 at the user's request, when the video took the centre (SV.3). Proportional
## steering since fw 0.3.0 makes small corrections with the stick, and the control box is
## the main way to drive. rover_link.gd still implements nudge(); nothing calls it now.

## Which pad buttons are currently held, name -> vector. Held rather than derived from
## the buttons themselves because a disabled Button never emits button_up, so the link
## dropping mid-press would otherwise leave a phantom press in the sum forever.
##
## Keys are always plain String, never StringName — touch and keyboard both write here and
## a mix of the two types would risk two entries for one control, which would double a
## throttle and leave a release unmatched.
var _held: Dictionary = {}
## Whether the drive pad was live at the last refresh, so a STALE pause ending is seen
## as an edge and the thumb still on the stick can be re-applied once (_refresh_drive_pad).
var _pad_was_enabled := false

## Arrow keys drive the same pad the touchscreen does (step 1.3 bench request). Mapping to
## button names rather than to vectors is deliberate: keyboard and touch then land in the
## same `_held` sum, so holding FORWARD on screen while tapping LEFT on the keyboard
## behaves exactly like holding both on screen.
const KEY_TO_BUTTON := {
	KEY_UP: "Forward",
	KEY_DOWN: "Back",
	KEY_LEFT: "Left",
	KEY_RIGHT: "Right",
}

## A panic key that is bigger than a mouse target and needs no aim. `stop` is honoured by
## the rover in every state, so this is always safe to hit.
const KEY_STOP := KEY_SPACE

var _display: Display = Display.DISCONNECTED
var _rover_mode := ""

## Whether the rover has been armed at least once since this connection opened.
## Before it has, `mode: safe` is simply the resting state and Scene 1 wants to read
## LINK ESTABLISHED. After it has, the same `mode: safe` means the failsafe tripped —
## a different thing, and the one worth showing loudly.
var _has_armed := false

const RttLog := preload("res://scripts/rtt_log.gd")
var _rtt_log := RttLog.new()

## The host-side detector reports rocks here rather than over the rover link (step 2.0e).
const DetectionApi := preload("res://scripts/detection_api.gd")
var _detection_api := DetectionApi.new()

## The physical joystick box (steps CB.2 and CB.4b, docs/control-box.md). Its sticks sit
## in `_held` and `_head_held` under BOX, beside the touch stick and the keys, and sum
## with them. Its buttons press the same handlers as the on-screen buttons.
const ControlBox := preload("res://scripts/control_box.gd")
var _control_box := ControlBox.new()
const BOX := "Box"
## Where the box's drive stick is now, (steer, throttle), whether or not it is driving.
var _box_drive := Vector2.ZERO
## True when the box's drive stick must come back to centre before it drives again: after
## STOP, after the link drops, connects or mismatches, and when the box first appears.
## Without it a stick held over through any of those would resume the throttle the moment
## the console allowed driving — and a reconnect must never resume a throttle.
var _box_latched := false
var _last_telemetry: Dictionary = {}

## Held rather than written straight to the label: the handshake lands before the first
## telemetry frame, and _refresh() clears the strip while still CONNECTING, so a
## write-once label got wiped and never came back.
var _firmware_text := "FW ---"


func _ready() -> void:
	_link.link_state_changed.connect(_on_link_changed)
	_link.telemetry_received.connect(_on_telemetry_received)
	_link.telemetry_stale_changed.connect(_on_stale_changed)
	_link.handshake_completed.connect(_on_handshake_completed)
	_link.rtt_updated.connect(_on_rtt_updated)
	_rtt_log.open()
	print("Analysis: %s" % _analysis_panel.table_summary())
	_detection_api.handler = _on_detection
	_detection_api.view_handler = _on_view
	_video_panel.feed.state_changed.connect(_on_video_state_changed)
	_analysis_panel.detector_state_changed.connect(_on_detector_state_changed)
	add_child(_detection_api)
	_control_box.drive_changed.connect(_on_box_drive)
	_control_box.head_changed.connect(_on_box_head)
	_control_box.online_changed.connect(_on_box_online)
	_control_box.button_pressed.connect(_on_box_button)
	add_child(_control_box)
	_schedule_touch_audit()

	# Debug affordance, like ROVER_URL and RTT_LOG: CONSOLE_SHOT=<path> captures the
	# window to a PNG and exits, so the layout can be reviewed without a person sitting
	# at the screen. Needs a real window — there is nothing to capture headless.
	var shot := OS.get_environment("CONSOLE_SHOT")
	if shot != "":
		_capture_and_quit(shot)

	# Hold-to-drive: the rover stops as soon as the operator lifts off. The link repeats
	# the command while held, because the rover cuts the motors after 500 ms of silence
	# (docs/protocol.md 6.5).
	_drive_stick.moved.connect(_on_drive_stick_moved)
	_drive_stick.released.connect(_on_drive_stick_released)
	_stop_button.pressed.connect(_on_stop_pressed)

	_head_stick.moved.connect(_on_head_stick_moved)
	_head_stick.released.connect(_on_head_stick_released)
	_head_centre.pressed.connect(_centre_head)

	_speed_button.pressed.connect(_on_speed_toggled)
	_link.speed_mode_changed.connect(_on_speed_mode_changed)
	_refresh_speed_button()
	_refresh_steering_label()

	_refresh()


## Stick up is forward, stick right is right. Inside the dead zone the stick asks for
## nothing, which is a release rather than a held zero — a thumb resting on the knob must
## not keep the rover armed at zero throttle.
##
## Steering goes out as the raw deflection. A proportional (`steerprop`) rover honours it
## continuously, through rover_link's expo curve; a three-position rover rounds it at
## ±0.5, and only then does the stick draw that threshold (_refresh_steering_label).
func _on_drive_stick_moved(value: Vector2) -> void:
	if value == Vector2.ZERO:
		_held.erase(STICK)
	else:
		_held[STICK] = Vector2(value.y * DRIVE_SPEED, value.x * STEER_DEMAND)
	_apply_pad()


func _on_drive_stick_released() -> void:
	_held.erase(STICK)
	_apply_pad()


## STOP also lets go of the stick, so a thumb still on it cannot re-arm the rover the
## next frame it moves.
func _on_stop_pressed() -> void:
	_drive_stick.release()
	_held.clear()
	# The box stick cannot be "released" from here, so it is made to come back to centre.
	_box_latched = _box_drive != Vector2.ZERO
	_link.send_stop()
	_refresh_steering_label()
	_highlight_held()


## Keyboard driving. Handled in _input rather than _unhandled_key_input, and marked
## handled, because Godot's default UI navigation also claims the arrow keys — without
## that the first press would move focus between pad buttons instead of driving.
##
## `echo` events are ignored: the OS auto-repeats a held key, and treating each repeat as
## a fresh press would re-arm the pad dozens of times a second. The physical hold is
## already covered — `rover_link.gd` owns the 150 ms command repeat.
func _input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or key.echo:
		return

	if key.keycode == KEY_STOP:
		if key.pressed:
			_on_stop_pressed()
		get_viewport().set_input_as_handled()
		return

	if KEY_TO_HEAD.has(key.keycode) or key.keycode == KEY_HEAD_CENTRE:
		get_viewport().set_input_as_handled()
		if not _head_enabled():
			return
		if key.keycode == KEY_HEAD_CENTRE:
			if key.pressed:
				_centre_head()
		elif key.pressed:
			_on_head_pressed(KEY_TO_HEAD[key.keycode])
		else:
			_on_head_released(KEY_TO_HEAD[key.keycode])
		return

	if not KEY_TO_BUTTON.has(key.keycode):
		return
	get_viewport().set_input_as_handled()

	# Gated on the same condition as the on-screen pad. Without this a keypress while the
	# link is down would leave an entry in `_held` that springs back to life on reconnect.
	if not _pad_enabled():
		return

	var button_name: String = KEY_TO_BUTTON[key.keycode]
	if key.pressed:
		_held[button_name] = DRIVE_VECTORS[button_name]
	else:
		_held.erase(button_name)
	_apply_pad()


## Sums the held buttons into one throttle and one steering demand, and sends that.
## Opposed presses cancel — FORWARD with BACK is a stop, LEFT with RIGHT is straight —
## which is the same answer the rover would reach anyway and avoids the pad arguing with
## itself about which finger won.
func _apply_pad() -> void:
	# Paused (STALE): the stick still reports movement so `_held` follows the thumb, but
	# nothing goes to the rover until telemetry is fresh again (_refresh_drive_pad).
	if not _pad_enabled():
		_link.release_drive()
		_refresh_steering_label()
		_highlight_held()
		return
	if _held.is_empty():
		_link.release_drive()
		_refresh_steering_label()
		_highlight_held()
		return

	var throttle := 0.0
	var steer := 0.0
	for vector: Vector2 in _held.values():
		throttle += vector.x
		steer += vector.y
	_link.hold_drive(clampf(throttle, -1.0, 1.0), clampf(steer, -1.0, 1.0))
	_refresh_steering_label()
	_highlight_held()


## Shows the keyboard's command on the drive stick's knob. A thumb shows its own state,
## but a key press otherwise gives no on-screen confirmation at all — and an operator who
## cannot tell whether the key registered will press it again.
func _highlight_held() -> void:
	_drive_stick.show_value(_keyboard_sum(_held, true))


## Sum of the keyboard entries only, as stick axes (x right, y up). `drive` swaps the
## (throttle, steer) order the drive entries are stored in.
func _keyboard_sum(held: Dictionary, drive: bool) -> Vector2:
	var total := Vector2.ZERO
	for name: String in held:
		if name == STICK:
			continue
		var vector: Vector2 = held[name]
		total += Vector2(vector.y, vector.x) if drive else vector
	return total


# --- Control box (step CB.2) --------------------------------------------------------

## The box's drive stick, (steer, throttle). It joins `_held` under BOX like the touch
## stick does, and goes through the same _apply_pad — so the repeat, the rate limit, the
## speed mode and the STALE pause all apply to it unchanged.
func _on_box_drive(value: Vector2) -> void:
	_box_drive = value
	if value == Vector2.ZERO:
		_box_latched = false
	var paused := _display == Display.STALE
	if _box_latched or value == Vector2.ZERO or not (_pad_enabled() or paused):
		_held.erase(BOX)
		# Link down, connecting or mismatched: a deflection now must not carry over.
		if not (_pad_enabled() or paused):
			_box_latched = value != Vector2.ZERO
	else:
		_held[BOX] = Vector2(value.y * DRIVE_SPEED, value.x * STEER_DEMAND)
	_apply_pad()


## The box's camera stick, a rate like the touch one: the head keeps turning while it is
## held over and stays where it is let go.
func _on_box_head(value: Vector2) -> void:
	var was_held := _head_held.has(BOX)
	if value == Vector2.ZERO or not _head_enabled():
		_head_held.erase(BOX)
		if was_held and _head_enabled():
			_send_head()  # the final angle, as for a stick release
	else:
		_head_held[BOX] = value
		if not was_held:
			_send_head()  # respond on the push, not a tick later
	_highlight_head()


## One press of a box button (step CB.4b). Each does exactly what its on-screen button or
## key does, under the same conditions — the box adds no way round any rule. A press
## arrives once; holding the button does nothing more (control_box.gd).
func _on_box_button(button: String) -> void:
	match button:
		"stop":
			_on_stop_pressed()
			# _on_stop_pressed latches the box from _box_drive, which a stick push in the
			# same datagram has not reached yet; the box's own reading already has it.
			if _control_box.drive != Vector2.ZERO:
				_box_latched = true
		"analyse":
			_analysis_panel.request_analyse()
		"speed":
			_on_speed_toggled()
		"centre":
			# The same gate as the C key: no head, or no live link, and it does nothing.
			if _head_enabled():
				_centre_head()


## A box appearing mid-session with its stick already over must not drive: it has to
## show centre first. The control box always reports the stick on coming online, so a
## stick at rest clears this straight away.
func _on_box_online(online: bool) -> void:
	if online:
		_box_latched = true
	_refresh_chips()


# --- Camera pan/tilt ------------------------------------------------------------------

## Deflection is a rate, not a position: the head keeps turning while the stick is held
## over, and stays put where the operator lets go. The first deflection sends at once,
## like a key press; after that _process carries it.
func _on_head_stick_moved(value: Vector2) -> void:
	var was_held := _head_held.has(STICK)
	if value == Vector2.ZERO:
		_head_held.erase(STICK)
		if was_held:
			_send_head()
	else:
		_head_held[STICK] = value
		if not was_held:
			_send_head()


func _on_head_stick_released() -> void:
	# Not when the release came from the stick being disabled under the finger — the
	# link is no longer one to send to.
	if _head_held.erase(STICK) and _head_enabled():
		# The final angle, as for a key release.
		_send_head()


func _on_head_pressed(name: StringName) -> void:
	_head_held[String(name)] = HEAD_VECTORS[String(name)]
	_send_head()  # respond on the press, not a tick later
	_highlight_head()


func _on_head_released(name: StringName) -> void:
	_head_held.erase(String(name))
	# The final angle, so the head stops where the operator let go rather than up to
	# HEAD_SEND_SEC short of it.
	_send_head()
	_highlight_head()


func _centre_head() -> void:
	_head_stick.release()
	_head_held.clear()
	_head_pose = Vector2.ZERO
	_send_head()
	_highlight_head()


func _process(delta: float) -> void:
	if _head_held.is_empty():
		return
	var direction := Vector2.ZERO
	for vector: Vector2 in _head_held.values():
		direction += vector
	_head_pose = _clamp_head(_head_pose + direction * HEAD_RATE_DEG_S * delta)
	_refresh_head_label()

	_head_send_timer += delta
	if _head_send_timer >= HEAD_SEND_SEC:
		_send_head()


func _send_head() -> void:
	_head_send_timer = 0.0
	_head_last_send_ms = Time.get_ticks_msec()
	_link.send_mast(_head_pose.x, _head_pose.y)
	_refresh_head_label()


func _clamp_head(pose: Vector2) -> Vector2:
	return Vector2(
		clampf(pose.x, HEAD_PAN_LIMITS.x, HEAD_PAN_LIMITS.y),
		clampf(pose.y, HEAD_TILT_LIMITS.x, HEAD_TILT_LIMITS.y))


func _head_enabled() -> bool:
	return _pad_enabled() and _link.has_capability("mast")


func _highlight_head() -> void:
	_head_stick.show_value(_keyboard_sum(_head_held, false))


func _refresh_head_label() -> void:
	if not _link.has_capability("mast"):
		_head_label.text = "PAN/TILT NOT FITTED"
		return
	_head_label.text = "PAN %+.0f°   TILT %+.0f°" % [_head_pose.x, _head_pose.y]


## Same gating as the drive pad, plus the capability: a rover that did not advertise
## `mast` gets no pan/tilt commands at all (docs/protocol.md 4.1).
func _refresh_head_pad() -> void:
	var enabled := _head_enabled()
	_head_centre.disabled = not enabled
	_head_stick.disabled = not enabled
	_mast_panel.modulate = Color.WHITE if enabled else Color(1, 1, 1, 0.35)
	if not enabled:
		# A disabled control never reports its release — see _refresh_drive_pad.
		_head_held.clear()
		_highlight_head()
	_refresh_head_label()


func _on_speed_toggled() -> void:
	_link.toggle_speed_mode()


func _on_speed_mode_changed(_mode: int) -> void:
	_refresh_speed_button()


## The pad's honesty about what steering actually does here (docs/protocol.md 6.4).
##
## Three-position steering with no throttle behind it moves the wheels and not the rover.
## An operator who presses LEFT expecting the old skid-steer pivot, sees nothing happen,
## and presses harder is the exact failure this label exists to prevent — so that state
## gets a loud amber line rather than silence.
func _refresh_steering_label() -> void:
	var kind: String = _link.steering_kind()

	# The ±0.5 lock guides mean something only on a three-position rover. On a servo they
	# would mark a threshold that does not exist.
	var guide := 0.5 if kind == "3-POSITION" else 0.0
	if _drive_stick.guide_x != guide:
		_drive_stick.guide_x = guide
		_drive_stick.queue_redraw()
	if kind.is_empty():
		_steering_label.text = "STEERING  ·  ---"
		_steering_label.modulate = COLOR_IDLE
		return

	if _link.is_steering_without_throttle():
		_steering_label.text = "WHEELS TURNED  ·  NO THROTTLE — ROVER WILL NOT MOVE"
		_steering_label.modulate = COLOR_WARN
		return

	_steering_label.text = "STEERING  ·  %s  ·  no turn on the spot" % kind
	_steering_label.modulate = COLOR_IDLE


## Which mode the pad is in has to be readable at a glance. An operator who believes
## they are in PRECISION and is not will put the rover into the glass.
func _refresh_speed_button() -> void:
	var precision: bool = _link.speed_mode == _link.Speed.PRECISION
	# Two lines: the button shares a ~300 px row with STOP, so it is ~150 px wide.
	_speed_button.text = "SPEED\n%s" % _link.speed_mode_name()
	_speed_button.button_pressed = precision
	_speed_button.modulate = COLOR_WARN if precision else COLOR_READY


func _on_link_changed(_new_state: int) -> void:
	_refresh()


func _on_stale_changed(_stale: bool) -> void:
	_refresh()


func _on_handshake_completed(rover_version: int, firmware: String, caps: Array) -> void:
	_firmware_text = "FW %s  v%d  [%s]" % [firmware, rover_version, ", ".join(caps)]
	# The steering kind arrives with the handshake, so the pad cannot label itself until
	# now — before this it does not know which rover it is talking to.
	_refresh_steering_label()
	_refresh()


func _on_rtt_updated(rtt: int, p95: int) -> void:
	var loss: float = _link.rtt_loss_pct
	_rtt_label.text = "RTT %d ms  p95 %d" % [rtt, p95]
	if loss >= 1.0:
		_rtt_label.text += "  loss %.0f%%" % loss

	# Coloured on the percentile, not the latest sample, so the strip reports the link's
	# behaviour rather than flickering on one unlucky frame.
	if p95 > RTT_CEILING_MS:
		_rtt_label.modulate = COLOR_FAULT
	elif p95 > RTT_TARGET_MS:
		_rtt_label.modulate = COLOR_WARN
	else:
		_rtt_label.modulate = COLOR_READY

	_rtt_log.append(rtt, p95, loss, _last_telemetry)


func _on_detection(element: String, label: String, confidence: float) -> bool:
	return _analysis_panel.on_detection(element, label, confidence)


func _on_detector_state_changed(_online: bool) -> void:
	_refresh_chips()


## One /view snapshot from the detector. The analysis panel acts on it; the video panel
## only captions the picture with it.
func _on_view(detections: Array) -> void:
	_analysis_panel.on_view(detections)
	_video_panel.on_view(detections)


func _on_video_state_changed(_state: int) -> void:
	_refresh_chips()


func _exit_tree() -> void:
	_rtt_log.close()


## Losing the window mid-press means the release will never arrive, so the repeat would
## keep driving a rover the operator is no longer looking at. Alt-tab must stop it.
func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_OUT or what == NOTIFICATION_WM_CLOSE_REQUEST:
		if is_instance_valid(_link):
			# A finger on a stick when the window goes is a release that will never be
			# delivered, exactly like a held key.
			_drive_stick.release()
			_head_stick.release()
			# The box is the exception, on focus loss only: its releases arrive over UDP
			# whether or not the window has focus, so the reason for letting go does not
			# apply. It was written for the detector's full-screen window, which used to
			# sit in front while driving; since SV.2 run-all.bat starts the detector with
			# no window, but any other window taking focus is the same case. Closing the
			# console still lets go of everything.
			var keep_box := what == NOTIFICATION_APPLICATION_FOCUS_OUT
			var box_drive: Variant = _held.get(BOX) if keep_box else null
			var box_head: Variant = _head_held.get(BOX) if keep_box else null
			_held.clear()
			# No command needed for the head — it holds where it is — but a held pan must
			# not carry on winding the angle while the window is away.
			_head_held.clear()
			if box_drive != null:
				_held[BOX] = box_drive
			if box_head != null:
				_head_held[BOX] = box_head
			_apply_pad()


func _capture_and_quit(path: String) -> void:
	# Long enough for the link to come up and telemetry to populate the strip, so the
	# capture shows a working console rather than its disconnected state. Override with
	# CONSOLE_SHOT_DELAY when the interesting state takes longer to reach — a detection,
	# say, which needs the detector running and a rock in front of the camera.
	var delay := 4.0
	var override := OS.get_environment("CONSOLE_SHOT_DELAY")
	if override != "":
		delay = maxf(0.5, float(override))
	await get_tree().create_timer(delay).timeout
	await RenderingServer.frame_post_draw
	var image := get_viewport().get_texture().get_image()
	var err := image.save_png(path)
	print("Screenshot: %s (%d)" % [path, err])
	get_tree().quit()


# --- Touch-target audit ---------------------------------------------------------------

## Nested containers re-sort over several frames, and measuring before they have settled
## reports an intermediate layout — which is worse than not measuring, because the numbers
## look authoritative.
func _schedule_touch_audit() -> void:
	await get_tree().create_timer(0.5).timeout
	_audit_touch_targets()


## Pixels per millimetre for the assumed panel, derived rather than hard-coded so that
## changing the display in step 0.4 changes one constant.
func _pixels_per_mm() -> float:
	var px := Vector2(
		ProjectSettings.get_setting("display/window/size/viewport_width"),
		ProjectSettings.get_setting("display/window/size/viewport_height"))
	var diagonal_px: float = px.length()
	var diagonal_in: float = ASSUMED_DIAGONAL_IN
	return diagonal_px / (diagonal_in * 25.4)


## Reports every interactive control in millimetres and complains about anything under
## MIN_TOUCH_MM. Runs on every startup, headless included, so the check is part of the
## smoke run rather than something to remember.
func _audit_touch_targets() -> void:
	var ppmm := _pixels_per_mm()
	var minimum := MIN_TOUCH_MM * ppmm
	var undersized := 0
	var lines: Array[String] = []

	for control in _interactive_controls():
		var size := control.size
		if control is VirtualJoystick:
			# The target is the drawn circle, not the rectangle it sits in.
			var diameter := minf(size.x, size.y)
			size = Vector2(diameter, diameter)
		var ok := size.x >= minimum and size.y >= minimum
		if not ok:
			undersized += 1
		lines.append("    %-10s %4d x %4d px   %5.1f x %5.1f mm   %s" % [
			control.name, size.x, size.y, size.x / ppmm, size.y / ppmm,
			"ok" if ok else "UNDERSIZED"])

	var viewport := get_viewport_rect().size
	print("Touch audit — assuming %.1f\" %dx%d panel, %.2f px/mm, %.0f px minimum"
			% [ASSUMED_DIAGONAL_IN,
			ProjectSettings.get_setting("display/window/size/viewport_width"),
			ProjectSettings.get_setting("display/window/size/viewport_height"),
			ppmm, minimum])
	print("    viewport actually %d x %d" % [viewport.x, viewport.y])
	if absf(viewport.y - float(
			ProjectSettings.get_setting("display/window/size/viewport_height"))) > 1.0:
		push_warning("Touch audit: viewport is not the assumed panel size; "
				+ "the millimetre figures below are not trustworthy")
	for line in lines:
		print(line)

	if undersized > 0:
		push_warning("Touch audit: %d control(s) below %.0f mm" % [undersized, MIN_TOUCH_MM])
	else:
		print("    all %d controls clear %.0f mm" % [lines.size(), MIN_TOUCH_MM])


func _interactive_controls() -> Array[Control]:
	var found: Array[Control] = [_drive_stick, _head_stick]
	var buttons: Array[Button] = []
	for root in [_drive_panel, _mast_panel, _analysis_panel]:
		_collect_buttons(root, buttons)
	found.append_array(buttons)
	return found


func _collect_buttons(node: Node, into: Array[Button]) -> void:
	for child in node.get_children():
		if child is Button:
			into.append(child)
		elif child is Node:
			_collect_buttons(child, into)


func _on_telemetry_received(data: Dictionary) -> void:
	_last_telemetry = data
	_rover_mode = str(data.get("mode", ""))
	if _rover_mode == "drive":
		_has_armed = true

	if data.has("battery_v"):
		var volts := float(data["battery_v"])
		_battery_label.text = "BATT %.2f V" % volts
		if volts <= BATTERY_CRITICAL_V:
			_battery_label.modulate = COLOR_FAULT
		elif volts <= BATTERY_LOW_V:
			_battery_label.modulate = COLOR_WARN
		else:
			_battery_label.modulate = COLOR_READY

	# Adopt the rover's pose while idle, so a console that connects to a head it did not
	# aim — or one that rebooted and re-centred — starts from where the head really is.
	var idle_ms := Time.get_ticks_msec() - _head_last_send_ms
	if data.has("pan") and data.has("tilt") and _head_held.is_empty() \
			and idle_ms >= HEAD_ADOPT_AFTER_MS:
		_head_pose = _clamp_head(Vector2(float(data["pan"]), float(data["tilt"])))
		_refresh_head_label()

	if data.has("rssi"):
		var rssi := int(data["rssi"])
		_rssi_label.text = "RSSI %d dBm" % rssi
		# Below about -75 dBm a 2.4 GHz link starts dropping frames — the number risk
		# R6 is judged on once the rover is inside the closed box (step 1.2).
		_rssi_label.modulate = COLOR_WARN if rssi <= -75 else COLOR_READY

	_refresh()


# --- Display state ------------------------------------------------------------------

func _resolve_display() -> Display:
	if _link.is_disconnected():
		return Display.DISCONNECTED
	if _link.is_connecting():
		return Display.CONNECTING
	if _link.is_incompatible():
		return Display.INCOMPATIBLE

	# Handshake agreed, but the first telemetry frame has not landed yet. Still
	# connecting — calling it stale would flash a warning on every connect.
	if not _link.has_telemetry():
		return Display.CONNECTING

	# A live socket with no telemetry behind it is not a working link.
	if _link.is_telemetry_stale():
		return Display.STALE
	if _rover_mode == "incompatible":
		return Display.INCOMPATIBLE
	if _rover_mode == "safe" and _has_armed:
		return Display.SAFE_MODE
	return Display.LINKED


func _refresh() -> void:
	var previous := _display
	_display = _resolve_display()
	if _display != previous:
		# Also the only way to observe the state machine in a headless run.
		print("Console: %s" % Display.keys()[_display])

	var text := ""
	var colour := COLOR_FAULT
	match _display:
		Display.DISCONNECTED:
			text = "LINK DOWN"
		Display.CONNECTING:
			text = "CONNECTING..."
			colour = COLOR_WARN
		Display.LINKED:
			text = "LINK ESTABLISHED"
			colour = COLOR_READY
		Display.SAFE_MODE:
			text = "SAFE MODE - FAILSAFE TRIPPED"
			colour = COLOR_WARN
		Display.STALE:
			# Says what the pad is doing, because the stick still moves under the thumb.
			text = "TELEMETRY STALE - DRIVE PAUSED"
			colour = COLOR_WARN
		Display.INCOMPATIBLE:
			text = "PROTOCOL MISMATCH (rover v%d, console v%d)" % [
				_link.rover_version, _link.PROTOCOL_VERSION]

	_link_label.text = text
	_link_label.modulate = colour

	_mode_label.text = "MODE %s" % (_rover_mode.to_upper() if _rover_mode != "" else "---")
	if _rover_mode == "drive":
		_mode_label.modulate = COLOR_READY
	elif _rover_mode == "incompatible":
		_mode_label.modulate = COLOR_FAULT
	elif _rover_mode == "safe":
		# Amber only if the failsafe took it out of drive. At rest, before the first
		# command, safe mode is simply where a healthy rover sits — and Scene 1 wants
		# this screen to read as ready, not as a warning.
		_mode_label.modulate = COLOR_WARN if _has_armed else COLOR_IDLE
	else:
		_mode_label.modulate = COLOR_IDLE

	if _display == Display.DISCONNECTED or _display == Display.CONNECTING:
		_battery_label.text = "BATT --.-- V"
		_battery_label.modulate = COLOR_IDLE
		_rssi_label.text = "RSSI --- dBm"
		_rssi_label.modulate = COLOR_IDLE
		_rtt_label.text = "RTT --- ms"
		_rtt_label.modulate = COLOR_IDLE
		_last_telemetry = {}
		_rover_mode = ""
		_has_armed = false
	if _display == Display.DISCONNECTED:
		# Only on a real drop. Clearing it while CONNECTING would wipe the handshake we
		# just completed, since the first telemetry frame has not arrived yet.
		_firmware_text = "FW ---"

	# The label gives way rather than widening the row past the screen: it is last in the
	# readiness row and is cut with an ellipsis when the chips need the room. The whole
	# text is on its tooltip.
	_firmware_label.text = _firmware_text
	_firmware_label.tooltip_text = _firmware_text

	_refresh_chips()
	_refresh_drive_pad()
	_refresh_head_pad()


## Scene 1: drive, pan/tilt and the detector all report green before the operator may proceed.
## A subsystem the rover did not advertise in `caps` is shown as NOT FITTED rather than
## as a fault — during Phases S and 1 only the drive exists, and a permanently red row
## would train the operator to ignore it.
func _refresh_chips() -> void:
	var live := _display == Display.LINKED or _display == Display.SAFE_MODE
	for subsystem in _chips:
		var chip: Label = _chips[subsystem]
		var shown: String = CHIP_NAMES.get(subsystem, subsystem.to_upper())
		if not _link.has_capability(subsystem):
			chip.text = "%s NOT FITTED" % shown
			chip.modulate = COLOR_IDLE
		elif live:
			chip.text = "%s READY" % shown
			chip.modulate = COLOR_READY
		else:
			chip.text = "%s NO DATA" % shown
			chip.modulate = COLOR_FAULT

	# Amber rather than red when down: the rover is fine, and the detector is usually just
	# not started yet — but the mission cannot identify anything without it.
	if _analysis_panel.detector_online():
		_detector_chip.text = "DETECTOR LIVE"
		_detector_chip.modulate = COLOR_READY
	else:
		_detector_chip.text = "DETECTOR OFFLINE"
		_detector_chip.modulate = COLOR_WARN

	# Grey rather than amber when absent: the box is optional, and the screen drives the
	# rover without it.
	if _control_box.is_online():
		_box_chip.text = "CONTROL BOX LIVE"
		_box_chip.modulate = COLOR_READY
	else:
		_box_chip.text = "CONTROL BOX OFF"
		_box_chip.modulate = COLOR_IDLE

	# Amber, not grey, when it is not live: once the detector's own window is gone this is
	# the operator's only view of the arena (step SV.2).
	var feed: Node = _video_panel.feed
	if feed.is_live():
		_video_chip.text = "VIDEO LIVE"
		_video_chip.modulate = COLOR_READY
	else:
		_video_chip.text = "VIDEO %s" % feed.state_name()
		_video_chip.modulate = COLOR_WARN


## The drive pad is live only when the link genuinely is. Safe mode still allows driving
## — a fresh command is precisely what re-arms the rover (docs/protocol.md 4.2) — but a
## stale, disconnected, or mismatched link must not leave usable-looking buttons.
## Whether driving is allowed at all. Safe mode counts as enabled — a fresh command is
## precisely what re-arms the rover (docs/protocol.md 4.2). Keyboard input is gated on the
## same predicate as the buttons, so there is one rule rather than two that can drift.
func _pad_enabled() -> bool:
	return _display == Display.LINKED or _display == Display.SAFE_MODE


func _refresh_drive_pad() -> void:
	var enabled := _pad_enabled()
	# STALE is a pause, not a loss: the socket is still open and the same rover is on the
	# other end, it has just gone quiet for a moment (the PC's Wi-Fi leaving the channel,
	# 2026-11-07 — gaps of 0.5-4 s). Nothing is sent while it lasts, exactly as before,
	# but a thumb still on the drive stick is kept, and when telemetry returns the stick's
	# *current* position goes out as a fresh command. Lifting off during the pause is an
	# ordinary release. Every other disabled state — link down, connecting, mismatch —
	# still lets go of everything, so a reconnect can never resume a throttle.
	var paused := _display == Display.STALE

	# The whole panel, so the S.13 speed toggle goes dead with the pad
	# rather than staying tappable against a rover that is not listening.
	var buttons: Array[Button] = []
	_collect_buttons(_drive_panel, buttons)
	for button in buttons:
		button.disabled = not enabled
	_drive_stick.disabled = not enabled and not paused
	_drive_panel.modulate = Color.WHITE if enabled else Color(1, 1, 1, 0.35)

	if not enabled:
		# A disabled Button never emits button_up, so a link that drops mid-press would
		# otherwise leave the repeat running against a rover that is already gone — and
		# leave a phantom press in `_held` that reappears the moment the link recovers.
		# Keys and buttons are let go even
		# when only paused: their releases are not delivered while the pad is disabled.
		var stick: Variant = _held.get(STICK)
		var box: Variant = _held.get(BOX)
		_held.clear()
		if paused and stick != null and _drive_stick.is_active():
			_held[STICK] = stick
		# The box stick is kept through a pause the same way; on any other loss it must
		# come back to centre before it drives again.
		if paused and box != null:
			_held[BOX] = box
		elif not paused:
			_box_latched = _box_drive != Vector2.ZERO
		_link.release_drive()
	elif not _pad_was_enabled and (
			(_held.has(STICK) and _drive_stick.is_active()) or _held.has(BOX)):
		# Back from a pause with the thumb still down: drive from where the stick is now.
		_apply_pad()
	_pad_was_enabled = enabled
	_refresh_steering_label()
	_highlight_held()
