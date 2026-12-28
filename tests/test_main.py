import time
from datetime import datetime, timedelta, timezone

import pytest

from main import load_events, main
from synchronize import interpret_events

UNTIL = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def stockholm(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Stockholm")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def load(tmp_path, *events):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:test"]
    for i, event in enumerate(events):
        uid = [] if "UID:" in event else [f"UID:{i}"]
        lines += ["BEGIN:VEVENT", *uid, *event.split("\n"), "END:VEVENT"]
    path = tmp_path / "calendar.ics"
    path.write_bytes("\r\n".join([*lines, "END:VCALENDAR", ""]).encode())
    return sorted(load_events(path, UNTIL), key=lambda e: e.timestamp)


def test_weekly_meeting_is_there_every_week(tmp_path):
    events = load(
        tmp_path,
        "UID:a\nSUMMARY:Standup\nDTSTART:20261207T083000Z\nDTEND:20261207T084500Z\n"
        "RRULE:FREQ=WEEKLY\nEXDATE:20261214T083000Z",
        "UID:a\nSUMMARY:Standup, moved\nRECURRENCE-ID:20261221T083000Z\n"
        "DTSTART:20261222T083000Z\nDTEND:20261222T084500Z",
    )
    assert [(e.timestamp.day, e.data["title"]) for e in events] == [
        (7, "Standup"),
        (22, "Standup, moved"),
        (28, "Standup"),
    ]


def test_nothing_from_the_future(tmp_path):
    assert not load(
        tmp_path, "SUMMARY:Party\nDTSTART:20270101T090000Z\nDTEND:20270101T100000Z"
    )


def test_all_day_is_a_day_in_the_users_timezone(tmp_path):
    [event] = load(
        tmp_path, "SUMMARY:Trip\nDTSTART;VALUE=DATE:20261224\nDTEND;VALUE=DATE:20261225"
    )
    assert event.timestamp == datetime(2026, 12, 23, 23, tzinfo=timezone.utc)
    assert event.duration == timedelta(days=1)


@pytest.mark.parametrize(
    "lines, duration",
    [("DURATION:PT45M", timedelta(minutes=45)), ("SEQUENCE:0", timedelta(0))],
)
def test_no_title_and_no_end(tmp_path, lines, duration):
    [event] = load(tmp_path, f"DTSTART:20261221T090000Z\n{lines}")
    assert event.data["title"] == "(No title)"
    assert event.duration == duration


def test_one_attendee_is_one_attendee(tmp_path):
    [event] = load(
        tmp_path,
        "DTSTART:20261221T090000Z\nDURATION:PT1H\nATTENDEE:mailto:anna@example.com",
    )
    assert event.data["attendees"] == ["mailto:anna@example.com"]


def test_cancelled_events_are_left_out(tmp_path):
    assert not load(tmp_path, "DTSTART:20261221T090000Z\nSTATUS:CANCELLED")


@pytest.mark.parametrize(
    "broken",
    [
        "DTSTART:nonsense",
        "DTSTART:20261221T090000Z\nRRULE:FREQ=DAILY;COUNT=-1",
        "DTSTART:20261221T090000Z\nDTSTART:20261222T090000Z",
    ],
)
def test_one_broken_event_does_not_stop_the_import(tmp_path, capsys, broken):
    [event] = load(
        tmp_path,
        "SUMMARY:Good\nDTSTART:20261221T090000Z\nDURATION:PT1H",
        f"SUMMARY:Broken\n{broken}",
    )
    assert event.data["title"] == "Good"
    assert "Broken" in capsys.readouterr().err


def test_unknown_calendar_timezone(tmp_path):
    path = tmp_path / "calendar.ics"
    path.write_text(
        "BEGIN:VCALENDAR\nX-WR-TIMEZONE:Pacific Standard Time\nBEGIN:VEVENT\nUID:1\n"
        "DTSTART:20261221T090000Z\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    assert len(load_events(path, UNTIL)) == 1


def test_night_with_a_clock_change(tmp_path):
    [event] = load(
        tmp_path,
        "DTSTART;TZID=Europe/Stockholm:20261024T220000\n"
        "DTEND;TZID=Europe/Stockholm:20261025T060000",
    )
    assert event.duration == timedelta(hours=9)


@pytest.mark.parametrize("content", ["", "<html></html>", "BEGIN:VCALENDAR\n"])
def test_damaged_file_keeps_the_last_import(tmp_path, monkeypatch, content):
    path = tmp_path / "calendar.ics"
    path.write_text(content)
    monkeypatch.setattr("sys.argv", ["main.py", str(path)])
    monkeypatch.setattr("main.ActivityWatchClient", None)
    with pytest.raises(SystemExit, match="not a complete calendar file"):
        main()


def test_google_event_without_title_and_all_day():
    [event] = interpret_events(
        [{"start": {"date": "2026-12-24"}, "end": {"date": "2026-12-25"}}]
    )
    assert event.data["label"] == "(No title)"
    assert event.timestamp == datetime(2026, 12, 23, 23, tzinfo=timezone.utc)
