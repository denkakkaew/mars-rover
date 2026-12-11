#!/usr/bin/env python3
"""Self-test for tools/control_box.py's decisions: parsing, scaling, calibration checks
and the buttons' debounce.

No box, no serial port and no test framework needed:

    python tools/test_control_box.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from control_box import (  # noqa: E402
    DEBOUNCE_LINES,
    MIN_PRESS_LINES,
    OLD_SKETCH_LINES,
    ButtonFilter,
    LineReader,
    Mapper,
    OldSketch,
    check_buttons_released,
    check_centres,
    demo_buttons_at,
    make_packet,
    parse_line,
    scale_axis,
)

UP = (False, False, False, False)
STOP = (True, False, False, False)
CENTRE = (False, False, False, True)


def test_parse_accepts_a_good_line() -> None:
    assert parse_line("J,512,498,510,505,0000\r\n") == ((512, 498, 510, 505), UP)


def test_parse_reads_each_button_in_order() -> None:
    assert parse_line("J,512,498,510,505,1000")[1] == STOP
    assert parse_line("J,512,498,510,505,0100")[1] == (False, True, False, False)
    assert parse_line("J,512,498,510,505,0010")[1] == (False, False, True, False)
    assert parse_line("J,512,498,510,505,0001")[1] == CENTRE
    assert parse_line("J,512,498,510,505,1111")[1] == (True, True, True, True)


def test_parse_rejects_everything_else() -> None:
    for line in (
        "",
        "# control-box 2",
        "J,512,498,510,505",            # the CB.1 line: no buttons
        "J,512,498,510,505,000",        # buttons cut short
        "J,512,498,510,505,00000",      # one button too many
        "J,512,498,510,505,0020",       # a button that is neither 0 nor 1
        "J,512,498,510,505,00x0",
        "J,512,498,510,505,",
        "J,512,498,510,505,0000,0",     # too long
        "J,512,498,510,5x5,0000",       # not a number
        "J,512,498,510,1024,0000",      # past the ADC's range
        "J,512,-1,510,505,0000",
        "K,512,498,510,505,0000",
    ):
        assert parse_line(line) is None, line


def test_scale_rest_and_ends() -> None:
    assert scale_axis(512, 512, 0.08) == 0.0
    assert scale_axis(1023, 512, 0.08) == 1.0
    assert scale_axis(0, 512, 0.08) == -1.0


def test_scale_dead_zone_is_zero_then_restarts_from_zero() -> None:
    # 8% of the 511 counts above centre is 40.9 counts.
    assert scale_axis(512 + 40, 512, 0.08) == 0.0
    assert scale_axis(512 - 40, 512, 0.08) == 0.0
    just_outside = scale_axis(512 + 45, 512, 0.08)
    assert 0.0 < just_outside < 0.02, just_outside


def test_scale_off_centre_pot_still_reaches_both_ends() -> None:
    assert scale_axis(1023, 600, 0.08) == 1.0
    assert scale_axis(0, 600, 0.08) == -1.0
    assert scale_axis(600, 600, 0.08) == 0.0


def test_scale_is_monotonic() -> None:
    previous = -2.0
    for raw in range(0, 1024):
        value = scale_axis(raw, 530, 0.08)
        assert -1.0 <= value <= 1.0
        assert value >= previous, raw
        previous = value


def test_centres_accepts_sticks_at_rest() -> None:
    samples = [(510 + i % 3, 498, 520, 505) for i in range(25)]
    centres, problems = check_centres(samples)
    assert problems == []
    assert centres == [511, 498, 520, 505]


def test_centres_refuses_a_held_stick() -> None:
    # Steady, but nowhere near mid-travel: someone is holding the throttle forward.
    _, problems = check_centres([(512, 900, 512, 512)] * 25)
    assert len(problems) == 1 and "throttle" in problems[0]


def test_centres_refuses_a_moving_stick() -> None:
    samples = [(512, 512, 480 + i * 3, 512) for i in range(25)]
    _, problems = check_centres(samples)
    assert len(problems) == 1 and "pan" in problems[0]


def test_mapper_axes() -> None:
    mapper = Mapper([512, 512, 512, 512], 0.08, {})
    fields = mapper.map((1023, 512, 0, 512))
    assert fields == {"drive": [1.0, 0.0], "head": [-1.0, 0.0]}


def test_mapper_invert_and_swap() -> None:
    mapper = Mapper([512, 512, 512, 512], 0.08, {"throttle": True})
    fields = mapper.map((512, 1023, 512, 512))
    assert fields["drive"] == [0.0, -1.0]
    # An inverted axis at rest stays a plain 0.0, never -0.0 on the wire.
    assert str(mapper.map((512, 512, 512, 512))["drive"][1]) == "0.0"

    swapped = Mapper([512, 512, 512, 512], 0.08, {}, swap_sticks=True)
    fields = swapped.map((1023, 512, 512, 0))
    assert fields == {"drive": [0.0, -1.0], "head": [1.0, 0.0]}


def feed(levels: list[tuple[bool, bool, bool, bool]]) -> list[list[str]]:
    buttons = ButtonFilter()
    return [buttons.update(level) for level in levels]


def test_buttons_at_rest_report_nothing() -> None:
    assert all(held == [] for held in feed([UP] * 50))


def test_buttons_a_one_line_blip_is_not_a_press() -> None:
    assert all(held == [] for held in feed([UP, STOP, UP, UP, STOP, UP] * 5))


def test_buttons_a_press_counts_after_the_debounce() -> None:
    held = feed([UP] * 3 + [STOP] * 20)
    first = next(i for i, h in enumerate(held) if h)
    assert first == 3 + DEBOUNCE_LINES - 1
    assert all(h == ["stop"] for h in held[first:])


def test_buttons_a_short_tap_is_stretched() -> None:
    # Two lines down, the shortest that passes the debounce, then let go.
    held = feed([STOP] * DEBOUNCE_LINES + [UP] * 20)
    assert sum(1 for h in held if h == ["stop"]) == MIN_PRESS_LINES
    assert held[-1] == []


def test_buttons_a_long_press_ends_after_the_debounce() -> None:
    held = feed([STOP] * 30 + [UP] * 10)
    assert held[29] == ["stop"]
    assert held[30] == ["stop"]  # one line up is still a blip
    assert held[30 + DEBOUNCE_LINES - 1] == []


def test_buttons_are_independent() -> None:
    held = feed([STOP] * 10 + [(True, False, False, True)] * 10 + [CENTRE] * 10)
    assert held[9] == ["stop"]
    assert held[19] == ["stop", "centre"]
    assert held[29] == ["centre"]


def test_calibration_refuses_a_pressed_button() -> None:
    assert check_buttons_released([UP] * 25) == []
    problems = check_buttons_released([UP] * 24 + [CENTRE])
    assert problems == ["CENTRE reads pressed"]


class FakeSerial:
    def __init__(self, lines: list[str]) -> None:
        self._lines = [line.encode() for line in lines]

    def readline(self) -> bytes:
        return self._lines.pop(0) if self._lines else b""


def test_reader_names_the_old_sketch() -> None:
    reader = LineReader(FakeSerial(["J,512,498,510,505\n"] * OLD_SKETCH_LINES))
    for _ in range(OLD_SKETCH_LINES - 1):
        assert reader.read() is None
    try:
        reader.read()
    except OldSketch:
        return
    raise AssertionError("a run of CB.1 lines was not reported")


def test_reader_forgives_a_stray_old_looking_line() -> None:
    good = "J,512,498,510,505,0000\n"
    stray = "J,512,498,510,505\n"
    lines = ([stray] * (OLD_SKETCH_LINES - 1) + [good]) * 3
    reader = LineReader(FakeSerial(lines))
    readings = [reader.read() for _ in lines]
    assert sum(1 for r in readings if r is not None) == 3


def test_packet_is_version_2_with_buttons() -> None:
    import json
    fields = {"drive": [0.0, 0.5], "head": [0.0, 0.0]}
    at_rest = json.loads(make_packet(7, fields, []))
    assert at_rest == {"v": 2, "seq": 7, "drive": [0.0, 0.5], "head": [0.0, 0.0],
                       "buttons": []}
    held = json.loads(make_packet(8, fields, ["stop", "centre"]))
    assert held["buttons"] == ["stop", "centre"]


def test_demo_buttons_press_each_in_turn_and_start_clean() -> None:
    assert demo_buttons_at(0.0) == [] and demo_buttons_at(2.9) == []
    assert demo_buttons_at(3.05) == ["speed"]
    assert demo_buttons_at(3.3) == []
    assert demo_buttons_at(6.1) == ["centre"]
    assert demo_buttons_at(9.1) == ["analyse"]
    assert demo_buttons_at(12.1) == ["stop"]
    assert demo_buttons_at(15.1) == ["speed"]


def main() -> int:
    tests = [(name, fn) for name, fn in sorted(globals().items())
             if name.startswith("test_") and callable(fn)]
    for name, fn in tests:
        fn()
        print(f"ok   {name}")
    print(f"{len(tests)} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
