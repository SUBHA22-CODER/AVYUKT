"""The stop rules of stage_test.py: .venv/Scripts/python -m pytest testing/vision_board"""

import stage_test


def rows(count, **last):
    good = {"hottest_c": 50.0, "clock_mhz": 2016, "available_mb": 3000}
    return [good] * (count - 1) + [good | last]


def test_normal_values_do_not_stop_the_test():
    assert stage_test.trouble(rows(60), []) is None


def test_stops_at_the_temperature_limit():
    warm = [{"hottest_c": 69.9, "clock_mhz": 2016, "available_mb": 3000}] * 60
    assert stage_test.trouble(warm, []) is None
    assert stage_test.trouble(rows(5, hottest_c=70.0), []) == "temperature 70.0 C"


def test_stops_when_it_heats_abnormally_fast():
    assert "in 10 s" in stage_test.trouble(rows(20, hottest_c=66.0), [])


def test_stops_when_the_processor_stays_slowed_down():
    slow = rows(20) + [{"hottest_c": 50.0, "clock_mhz": 1400, "available_mb": 3000}] * 10
    assert "clock" in stage_test.trouble(slow, [])
    assert stage_test.trouble(rows(30, clock_mhz=1400), []) is None  # one low value is normal


def test_stops_on_low_memory_and_on_kernel_power_messages():
    assert "memory" in stage_test.trouble(rows(20, available_mb=400), [])
    assert "kernel" in stage_test.trouble(rows(20), ["usb 1-1: over-current condition"])
    assert stage_test.trouble(rows(20), ["docker0: port 1 entered disabled state"]) is None


def test_only_a_complete_passed_step_unlocks_the_next():
    full = {"step": 1, "result": "PASSED", "planned_seconds": 120}
    assert stage_test.unlocks_next(full)
    assert not stage_test.unlocks_next(full | {"planned_seconds": 45})
    assert not stage_test.unlocks_next(full | {"result": "STOPPED"})


def test_missing_values_are_not_treated_as_good_or_bad_numbers():
    empty = [{"hottest_c": None, "clock_mhz": None, "available_mb": None}] * 20
    assert stage_test.trouble(empty, []) is None
