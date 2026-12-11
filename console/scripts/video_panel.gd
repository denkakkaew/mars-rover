extends PanelContainer
## The video panel (step SV.2, docs/single-screen-plan.md): the detector's annotated view
## of the arena, a notice over it whenever that view cannot be trusted, and a caption line
## underneath.
##
## The picture comes from video_feed.gd, which this panel creates and exposes as `feed`
## so the console can put its state in the readiness row. The caption's object line comes
## from the detector's /view snapshots (on_view), the same ones the analysis panel reads.
## The served frames carry only the boxes; the banner and the frame rate that the
## detector's own window drew on the picture are drawn here as widgets instead.
##
## Like the detector's window, the caption never names what an object is. Naming the
## sample is the analysis panel's job, after the operator analyses it.

const VideoFeed := preload("res://scripts/video_feed.gd")

## The detector posts ~4 snapshots a second; none for this long and the caption stops
## claiming to know what is in view. Matches analysis_panel.gd's VIEW_STALE_SEC.
const VIEW_STALE_MSEC := 2000

## The last snapshot is this old and whatever it saw no longer counts as in view. Matches
## analysis_panel.gd's LOST_SEC, so the caption and the analysis panel never disagree
## about whether an object is there.
const VIEW_LOST_MSEC := 750

const COLOR_READY := Color("3ddc84")
const COLOR_WARN := Color("ffb300")
const COLOR_IDLE := Color("78909c")

## How far a stale picture is dimmed. Enough that it cannot be read as live, not so much
## that the last view of the arena is lost.
const STALE_DIM := Color(0.45, 0.45, 0.45, 1.0)

var feed := VideoFeed.new()

@onready var _picture: TextureRect = $Column/Screen/Picture
@onready var _notice: Label = $Column/Screen/Notice
@onready var _objects: Label = $Column/Caption/Objects
@onready var _rate: Label = $Column/Caption/Rate

var _view_count := 0
var _last_view_msec := -VIEW_STALE_MSEC - 1


func _ready() -> void:
	feed.texture_changed.connect(_on_texture_changed)
	feed.state_changed.connect(_on_state_changed)
	add_child(feed)
	_on_state_changed(feed.state)


## One /view snapshot from the detector: every confident detection in the current frame.
func on_view(detections: Array) -> void:
	_view_count = detections.size()
	_last_view_msec = Time.get_ticks_msec()


func _process(_delta: float) -> void:
	_refresh_caption()
	# The reason can change while OFFLINE (a refused connect, then a timeout), so the
	# notice is kept current rather than set once on the edge.
	if feed.state == VideoFeed.State.OFFLINE:
		_notice.text = _offline_text()


func _on_texture_changed(texture: Texture2D) -> void:
	_picture.texture = texture


func _on_state_changed(state: int) -> void:
	match state:
		VideoFeed.State.LIVE:
			_notice.visible = false
			_picture.modulate = Color.WHITE
		VideoFeed.State.STALE:
			_notice.visible = true
			_notice.text = "VIDEO STALE"
			_notice.modulate = COLOR_WARN
			_picture.modulate = STALE_DIM
		VideoFeed.State.CONNECTING:
			_notice.visible = true
			_notice.text = "CONNECTING TO VIDEO …"
			_notice.modulate = COLOR_IDLE
			_picture.modulate = STALE_DIM
		_:
			_notice.visible = true
			_notice.text = _offline_text()
			_notice.modulate = COLOR_WARN
			_picture.modulate = STALE_DIM


func _offline_text() -> String:
	var why := feed.last_error()
	return "NO VIDEO  ·  detector not running" + ("\n" + why if why != "" else "")


func _refresh_caption() -> void:
	var age := Time.get_ticks_msec() - _last_view_msec
	if age > VIEW_STALE_MSEC:
		_objects.text = "DETECTOR OFFLINE"
		_objects.modulate = COLOR_WARN
	elif _view_count == 0 or age > VIEW_LOST_MSEC:
		_objects.text = "no object in view"
		_objects.modulate = COLOR_IDLE
	else:
		_objects.text = "OBJECT DETECTED" if _view_count == 1 \
				else "%d OBJECTS DETECTED" % _view_count
		_objects.modulate = COLOR_READY

	if feed.is_live():
		_rate.text = "%.1f fps" % feed.fps
		_rate.modulate = COLOR_IDLE
	else:
		_rate.text = "--- fps"
		_rate.modulate = COLOR_IDLE
