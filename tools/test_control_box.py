#!/usr/bin/env python3
"""Self-test for tools/control_box.py's decisions: parsing, scaling, calibration checks.

No box, no serial port and no test framework needed:

    python tools/test_control_box.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from control_box import Mapper, check_centres, parse_line, scale_axis  # noqa: E402


def test_parse_accepts_a_good_line() -> None:
    assert parse_line("J,512,498,510,505\r\n") == (512, 498, 510, 505)


def test_parse_rejects_everything_else() -> None:
    for line in (
        "",
        "# control-box 1",
        "J,512,498,510",          # cut short
        "J,512,498,510,505,0",    # too long
        "J,512,498,510,5x5",      # not a number
        "J,512,498,510,1024",     # past the ADC's range
        "J,512,-1,510,505",
        "K,512,498,510,505",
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
