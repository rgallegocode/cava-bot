from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from smolagents import tool

CALENDAR_PATH = Path(__file__).resolve().parent.parent / "data" / "calendar.yaml"
SPANISH_WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def upcoming_events(today: date, days: int = 7, path: Path = CALENDAR_PATH) -> list[tuple[date, str]]:
    """Calendar events from today to `days` days ahead, sorted by date."""
    with open(path, encoding="utf-8") as stream:
        events = yaml.safe_load(stream).get("events", [])
    until = today + timedelta(days=days)
    return sorted((e["date"], e["name"]) for e in events if today <= e["date"] <= until)


@tool
def get_upcoming_events(days: int = 7) -> str:
    """Gets the scheduled market-moving events (Fed and ECB rate decisions) from today to the given number of days ahead. Use it for the "what to watch" part of a report instead of guessing dates from the news.
    Args:
        days: How many days ahead to look, e.g. 7 for the coming week. Defaults to 7.
    """
    today = datetime.now(ZoneInfo("Europe/Madrid")).date()
    try:
        events = upcoming_events(today, days)
    except Exception as e:
        return f"Error reading the economic calendar: {e}"
    if not events:
        return f"No Fed or ECB decisions scheduled in the next {days} days."
    return "\n".join(
        f"- {SPANISH_WEEKDAYS[d.weekday()]} {d:%d/%m/%Y}" + (" (HOY)" if d == today else "") + f": {name}"
        for d, name in events
    )
