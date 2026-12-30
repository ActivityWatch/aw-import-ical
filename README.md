aw-import-ical
==============

An `.ical` importer and Google Calendar synchronizer for ActivityWatch.

It copies your calendar into ActivityWatch, so that you see your meetings next to what you did. It does not write to your calendar.

## Setup

Requires Python 3.10+ and [poetry](https://python-poetry.org/docs/#installation).

```sh
git clone https://github.com/ActivityWatch/aw-import-ical
cd aw-import-ical
poetry install
```

## Import a calendar file

Most calendar apps can export an `.ics` file. In Google Calendar: Settings, "Import & export", "Export". That gives you a zip with one `.ics` file per calendar, so unpack it first.

With ActivityWatch running:

```sh
poetry run python3 main.py work.ics private.ics
```

The events are then in the Timeline, in a row called `ical-import`. The Timeline opens on the last hours, so choose "Date range" to see older days. Repeating events are there every time they took place, and nothing is imported that is more than two days ahead. Importing again replaces the last import, so name all your files each time.

## Copy from Google Calendar

This needs access to the Google Calendar API: enable it in the [Google API Console](https://console.developers.google.com/), download `credentials.json` and place it in the aw-import-ical folder. Then:

```sh
poetry run python3 synchronize.py
```

The events end up in a row called `aw-calendar-import`.

Both scripts write to your normal ActivityWatch. With `--testing` they use a testing server (port 5666) instead.
