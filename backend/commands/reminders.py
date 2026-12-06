"""Reminder command parsing for text and voice input."""

import calendar
import re
from datetime import datetime, timedelta, timezone


RECURRENCE_WORDS = {
    "day": "daily",
    "daily": "daily",
    "week": "weekly",
    "weekly": "weekly",
    "month": "monthly",
    "monthly": "monthly",
}


WEEKDAYS = {
    name.lower(): index
    for index, name in enumerate(calendar.day_name)
}


def _parse_time(text: str):
    match = re.search(
        r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b",
        text,
        re.IGNORECASE,
    )

    if not match:
        return None

    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = match.group(3)

    if minute > 59 or hour < 1 or hour > 12:
        return None

    if meridiem:
        if meridiem.lower() == "pm" and hour != 12:
            hour += 12

        if meridiem.lower() == "am" and hour == 12:
            hour = 0

    return hour, minute


def parse_reminder(
    text: str,
    now: datetime | None = None,
    timezone_offset_minutes: int = 0,
):
    """
    Parse common reminder phrases.

    Examples:
        Remind me tomorrow at 3 PM to call Mom
        Remind me every day at 8 AM to take medicine
        Remind me every Monday at 9 AM to submit my report
        Remind me every month on the 15th at 10 AM to pay rent
    """

    original = text.strip()

    is_reminder = (
        re.match(r"^remind\s+me\s+to\b", original, re.IGNORECASE)
        or re.search(r"\bremind\s+me\b", original, re.IGNORECASE)
    )

    if not is_reminder:
        return None

    if now is None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)

    # Convert the current UTC time into the user's local time
    # before comparing it with the requested reminder time.
    now = now + timedelta(
        minutes=timezone_offset_minutes
    )
    
    recurrence = "once"

    recurring_match = re.search(
        r"\bevery\s+"
        r"(day|daily|week|weekly|month|monthly|"
        r"Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b",
        original,
        re.IGNORECASE,
    )

    if recurring_match:
        recurrence = RECURRENCE_WORDS.get(
            recurring_match.group(1).lower(),
            "weekly",
        )

    parsed_time = _parse_time(original)

    if parsed_time is None:
        return {
            "error": (
                "What time should I remind you? "
                "For example: "
                "'remind me tomorrow at 3 PM to call Mom'."
            )
        }

    hour, minute = parsed_time

    # Remove the command wording so only the reminder message remains.
    message = re.sub(
        r"^remind\s+me\s+",
        "",
        original,
        flags=re.IGNORECASE,
    )

    message = re.sub(
        r"\bevery\s+"
        r"(day|daily|week|weekly|month|monthly|"
        r"Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b",
        "",
        message,
        flags=re.IGNORECASE,
    )

    message = re.sub(
        r"\bat\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?\b",
        "",
        message,
        flags=re.IGNORECASE,
    )

    message = re.sub(
        r"^(today|tomorrow)\s+",
        "",
        message,
        flags=re.IGNORECASE,
    )

    message = re.sub(
        r"^on\s+(?:the\s+)?\d{1,2}(?:st|nd|rd|th)?\s+",
        "",
        message,
        flags=re.IGNORECASE,
    )

    message = re.sub(
        r"\b(today|tomorrow)\b",
        "",
        message,
        flags=re.IGNORECASE,
    )

    message = re.sub(
        r"^to\s+",
        "",
        message,
        flags=re.IGNORECASE,
    ).strip()

    if not message:
        return {
            "error": "What would you like me to remind you about?"
        }

    # Determine the local calendar date.
    local_date = now.date()

    if re.search(r"\btomorrow\b", original, re.IGNORECASE):
        local_date += timedelta(days=1)

    elif recurrence == "weekly":
        weekday_match = re.search(
            r"\bevery\s+"
            r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b",
            original,
            re.IGNORECASE,
        )

        if weekday_match:
            target_day = WEEKDAYS[
                weekday_match.group(1).lower()
            ]

            days_ahead = (
                target_day - local_date.weekday()
            ) % 7

            local_date += timedelta(days=days_ahead)

            if (
                local_date == now.date()
                and (hour, minute) <= (now.hour, now.minute)
            ):
                local_date += timedelta(days=7)

    elif recurrence == "monthly":
        day_match = re.search(
            r"\bevery\s+month\s+"
            r"(?:on\s+the\s+)?(\d{1,2})",
            original,
            re.IGNORECASE,
        )

        if day_match:
            requested_day = int(day_match.group(1))

            local_date = local_date.replace(
                day=min(
                    requested_day,
                    calendar.monthrange(
                        local_date.year,
                        local_date.month,
                    )[1],
                )
            )

    local_datetime = datetime.combine(
        local_date,
        datetime.min.time(),
    ).replace(
        hour=hour,
        minute=minute,
    )

    # If the requested one-time or daily time already passed today,
    # schedule it for the next day.
    if recurrence in ("once", "daily"):
        if local_datetime <= now:
            local_datetime += timedelta(days=1)

    elif recurrence == "weekly":
        if local_datetime <= now:
            local_datetime += timedelta(days=7)

    elif recurrence == "monthly":
        if local_datetime <= now:
            next_month = local_datetime.month + 1
            next_year = local_datetime.year

            if next_month == 13:
                next_month = 1
                next_year += 1

            local_datetime = local_datetime.replace(
                year=next_year,
                month=next_month,
                day=min(
                    local_datetime.day,
                    calendar.monthrange(
                        next_year,
                        next_month,
                    )[1],
                ),
            )

    # Convert browser-local time to UTC.
    utc_datetime = local_datetime - timedelta(
        minutes=timezone_offset_minutes
    )

    return {
        "message": message,
        "remind_at": utc_datetime,
        "recurrence": recurrence,
    }