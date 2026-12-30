import argparse
import sys
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import recurring_ical_events
from aw_client import ActivityWatchClient
from aw_core.models import Event
from icalendar import Calendar
from requests.exceptions import ConnectionError

BUCKET_NAME = "ical-import"


def coerce2datetime(d):
    """All-day events and times without a timezone are in the user's own timezone."""
    if not isinstance(d, datetime):
        d = datetime.combine(d, time())
    return d if d.tzinfo else d.astimezone()


def expand(calendar, until):
    start = datetime(1970, 1, 1, tzinfo=timezone.utc)
    return recurring_ical_events.of(calendar).between(start, until)


def is_readable(event, until):
    calendar = Calendar()
    calendar.add_component(event)
    try:
        expand(calendar, until)
        return True
    except Exception:
        return False


def occurrences(calendar, until):
    """Every time an event took place: a weekly meeting is one entry in the file."""
    try:
        ZoneInfo(calendar.get("X-WR-TIMEZONE", "UTC"))
    except Exception:  # not a name we know, the events have their own timezones
        del calendar["X-WR-TIMEZONE"]

    try:
        return expand(calendar, until)
    except Exception:  # one unreadable event must not stop the others
        for event in calendar.walk("VEVENT"):
            if not is_readable(event, until):
                calendar.subcomponents.remove(event)
                title = event.get("summary", "(No title)")
                print(f"Left out, can't be read: {title}", file=sys.stderr)
        return expand(calendar, until)


def read_calendars(filepath):
    with open(filepath, "rb") as f:
        content = f.read()
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    try:
        calendars = Calendar.from_ical(text, multiple=True)
    except ValueError:
        calendars = []
    if not calendars:
        sys.exit(f"{filepath} is not a complete calendar file. Nothing was imported.")
    return calendars


def load_events(filepath, until=None):
    # Like the synchronizer: nothing that is more than two days ahead
    until = until or datetime.now(timezone.utc) + timedelta(days=2)

    events = []
    for calendar in read_calendars(filepath):
        for component in occurrences(calendar, until):
            if component.get("status") == "CANCELLED":
                continue
            # In UTC, so that a night with a clock change has its real length
            start = coerce2datetime(component.decoded("dtstart")).astimezone(
                timezone.utc
            )
            end = coerce2datetime(component.decoded("dtend")).astimezone(timezone.utc)

            # A single attendee is a string, several are a list
            attendees = component.get("attendee") or []
            if not isinstance(attendees, list):
                attendees = [attendees]

            events.append(
                Event(
                    timestamp=start,
                    duration=end - start,
                    data={
                        "title": str(component.get("summary") or "(No title)"),
                        "attendees": [str(attendee) for attendee in attendees],
                    },
                )
            )
    return events


def main():
    parser = argparse.ArgumentParser(description="Import calendars into ActivityWatch")
    parser.add_argument("files", nargs="+", help=".ics or .ical files")
    parser.add_argument(
        "--testing", action="store_true", help="use the testing server (port 5666)"
    )
    args = parser.parse_args()

    events = [event for path in args.files for event in load_events(path)]
    print(f"Loaded {len(events)} events")
    if not events:
        sys.exit("Nothing to import, ActivityWatch was not changed.")

    aw = ActivityWatchClient("aw-import-ical", testing=args.testing)
    try:
        # Importing again replaces the last import
        if BUCKET_NAME in aw.get_buckets():
            aw.delete_bucket(BUCKET_NAME, force=True)
        aw.create_bucket(BUCKET_NAME, "calendar")
        aw.insert_events(BUCKET_NAME, events)
    except ConnectionError:
        sys.exit(f"No answer from {aw.server_address}. Is ActivityWatch running?")
    print(f"Imported into {aw.server_address}, bucket {BUCKET_NAME}")


if __name__ == "__main__":
    main()


"""
Basic query:

events = query_bucket(find_bucket('ical-import'));
RETURN = filter_keyvals_regex(events, 'title', '\\<\\>'));
"""
