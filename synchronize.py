import argparse
import os
from datetime import datetime, timedelta, timezone
import pickle
import os.path
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from aw_core.models import Event
from aw_client import ActivityWatchClient

# If modifying these scopes, delete the file token.pickle.
SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]
calendarId = "primary"


def get_credentials():
    creds = None
    # The file token.pickle stores the user's access and refresh tokens, and is
    # created automatically when the authorization flow completes for the first
    # time.
    if os.path.exists("token.pickle"):
        with open("token.pickle", "rb") as token:
            creds = pickle.load(token)
    # If there are no (valid) credentials available, let the user log in.
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = flow.run_local_server(port=0)
        # Save the credentials for the next run
        with open("token.pickle", "wb") as token:
            pickle.dump(creds, token)
    return creds


def capture_events():
    # Only events up to 2 days from now are stored
    time_max = datetime.now(timezone.utc) + timedelta(days=2)
    time_max = datetime.strftime(time_max, "%Y-%m-%dT%H:%M:%S%z")
    service = build("calendar", "v3", credentials=get_credentials())

    events_list = []
    page_token = None
    while True:
        events_result = (
            service.events()
            .list(
                calendarId=calendarId,
                singleEvents=True,
                pageToken=page_token,
                timeMax=time_max,
            )
            .execute()
        )
        events_list.extend(events_result.get("items", []))
        page_token = events_result.get("nextPageToken")
        if page_token is None:
            return events_list


def interpret_events(list_of_events):
    events_to_insert = []
    for event in list_of_events:
        # Events without a title, and private ones, have no summary
        label = event.get("summary", "(No title)")
        datastr = {"label": label}
        if event["start"].get("dateTime") is not None:
            start = event["start"].get("dateTime")
            start_time = datetime.strptime(start, "%Y-%m-%dT%H:%M:%S%z")
        else:
            start = event["start"].get("date")
            start_time = datetime.strptime(start, "%Y-%m-%d").astimezone()
        if event["end"].get("dateTime") is not None:
            end = event["end"].get("dateTime")
            end_time = datetime.strptime(end, "%Y-%m-%dT%H:%M:%S%z")
        else:
            end = event["end"].get("date")
            end_time = datetime.strptime(end, "%Y-%m-%d").astimezone()

        # In UTC, so that a day with a clock change has its real length
        duration = end_time.astimezone(timezone.utc) - start_time.astimezone(
            timezone.utc
        )
        event = Event(timestamp=start_time.isoformat(), duration=duration, data=datastr)
        events_to_insert.append(event)

    return events_to_insert


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Copy Google Calendar to ActivityWatch"
    )
    parser.add_argument(
        "--testing", action="store_true", help="use the testing server (port 5666)"
    )
    args = parser.parse_args()

    captured_events = capture_events()

    events_to_insert = interpret_events(captured_events)

    if events_to_insert:
        aw = ActivityWatchClient("aw-import-ical", testing=args.testing)
        bucket_name = "aw-calendar-import"
        try:
            aw.delete_bucket(bucket_name, force=True)
        except Exception:
            print("Bucket doesn't exist")

        try:
            aw.create_bucket(bucket_name, "calendar")
            aw.insert_events(bucket_name, events_to_insert)
        except Exception as e:
            print(f"something went wrong: {e!r}")
