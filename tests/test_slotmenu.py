from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ftbot import slotmenu

SG = ZoneInfo("Asia/Singapore")
NOW = datetime(2026, 12, 17, 11, 7, 30, tzinfo=SG)


def _data(step: slotmenu.Step) -> list[str]:
    return [data for row in step.rows for _, data in row]


def test_earliest_start_rounds_up_to_quarter() -> None:
    assert slotmenu.earliest_start(NOW) == datetime(2026, 12, 17, 11, 45,
                                                    tzinfo=SG)
    exact = datetime(2026, 12, 17, 11, 0, tzinfo=SG)
    assert slotmenu.earliest_start(exact) == exact + timedelta(minutes=30)


def test_day_step_lists_two_weeks() -> None:
    step = slotmenu.day_step(NOW)
    days = [d for d in _data(step) if d.startswith("os:d:")]
    assert len(days) == 14
    assert days[0] == "os:d:20261217" and days[-1] == "os:d:20261230"
    assert step.rows[0][0][0] == "Today"
    assert all(len(d.encode()) <= 64 for d in _data(step))


def test_hour_and_minute_steps_skip_the_past() -> None:
    hours = slotmenu.hour_step(NOW, "20261217")
    assert hours is not None
    assert _data(hours)[0] == "os:h:20261217:11"
    minutes = slotmenu.minute_step(NOW, "20261217", "11")
    assert minutes is not None
    assert [d for d in _data(minutes) if d.startswith("os:m:")] == [
        "os:m:20261217:1145"]
    assert slotmenu.minute_step(NOW, "20261217", "10") is None
    tomorrow = slotmenu.hour_step(NOW, "20261218")
    assert tomorrow is not None and _data(tomorrow)[0].endswith(":00")


def test_length_then_confirm() -> None:
    lengths = slotmenu.length_step(NOW, "20261218", "1400", SG)
    assert lengths is not None
    picks = [d for d in _data(lengths) if d.startswith("os:c:")]
    assert len(picks) == len(slotmenu.LENGTHS)
    assert lengths.rows[0][0][0] == "1h (to 15:00)"
    _, _, ts, minutes = picks[1].split(":")
    confirm = slotmenu.confirm_step(NOW, int(ts), int(minutes), SG)
    assert confirm is not None
    assert "Fri 18 Dec 14:00 to 15:30" in confirm.text
    assert _data(confirm)[0] == f"open:{ts}:90"
    begin = datetime(2026, 12, 18, 14, 0, tzinfo=SG)
    assert int(ts) == int(begin.astimezone(timezone.utc).timestamp())


def test_confirm_refuses_past_or_odd_length() -> None:
    past = int(datetime(2026, 12, 17, 11, 15, tzinfo=SG).timestamp())
    assert slotmenu.confirm_step(NOW, past, 60, SG) is None
    later = int(datetime(2026, 12, 18, 14, 0, tzinfo=SG).timestamp())
    assert slotmenu.confirm_step(NOW, later, 45, SG) is None


def test_move_steps_carry_the_old_slot() -> None:
    prefix = "mv:1766037600"
    days = slotmenu.day_step(NOW, prefix, "sl:mv")
    assert days.text.startswith("Move the slot")
    assert _data(days)[0] == f"{prefix}:d:20261217"
    assert ("Back", "sl:mv") in days.rows[-1]
    lengths = slotmenu.length_step(NOW, "20261218", "1400", SG, prefix)
    assert lengths is not None
    pick = [d for d in _data(lengths) if d.startswith(f"{prefix}:c:")][0]
    ts, minutes = pick.split(":")[3:]
    confirm = slotmenu.confirm_step(NOW, int(ts), int(minutes), SG, prefix,
                                    "from Thu 17 Dec 20:00")
    assert confirm is not None
    assert "Move your slot from Thu 17 Dec 20:00 to Fri 18 Dec 14:00" \
        in confirm.text
    assert "close the old one only if the new one opened" in confirm.text
    assert _data(confirm)[0] == f"mvgo:1766037600:{ts}:60"
    assert all(len(d.encode()) <= 64 for d in _data(confirm))
