"""Deterministic date and deadline detection for June Mail.

Core design rule: never invent precision. Every detected phrase keeps its
raw text. normalized_date is only filled in when the phrase is genuinely
unambiguous (a full day + month + year) or is a relative phrase that can
be resolved against a reference datetime (usually the email's own date).
"""

import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from .models import DateSignal

MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12,
    "dec": 12,
}

WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4,
    "saturday": 5, "sunday": 6,
}

DEADLINE_PHRASES = (
    "deadline", "last date", "last day", "final date", "submit by",
    "submit before", "must be submitted", "submissions close",
    "applications close", "application closes", "register by",
    "registration closes", "registrations close", "apply by", "closes on",
    "closing date", "ends on", "expires on", "expiry", "due by", "due date",
    "rsvp by", "cut off", "cutoff", "last chance",
)

EVENT_PHRASES = (
    "event", "webinar", "workshop", "hackathon", "meetup", "conference",
    "session", "seminar", "orientation", "training",
)

_MONTH_ALTERNATION = "|".join(sorted(MONTHS, key=len, reverse=True))
_WEEKDAY_ALTERNATION = "|".join(sorted(WEEKDAYS, key=len, reverse=True))

_EXPLICIT_DAY_MONTH_YEAR = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(" + _MONTH_ALTERNATION + r")\.?,?\s+(\d{4})\b",
    re.IGNORECASE,
)

_EXPLICIT_MONTH_DAY_YEAR = re.compile(
    r"\b(" + _MONTH_ALTERNATION + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
    re.IGNORECASE,
)

_EXPLICIT_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")

# Month + day with no year. Cannot be resolved exactly, so it stays raw.
_PARTIAL_MONTH_DAY = re.compile(
    r"\b(" + _MONTH_ALTERNATION + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b",
    re.IGNORECASE,
)

# 15/10/2026 could be day/month or month/day. Captured, never normalized.
_AMBIGUOUS_NUMERIC = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})\b")

_WEEKDAY_PHRASE = re.compile(
    r"\b(this|next|coming|by|before)\s+(" + _WEEKDAY_ALTERNATION + r")\b",
    re.IGNORECASE,
)

_BARE_WEEKDAY = re.compile(r"\b(" + _WEEKDAY_ALTERNATION + r")\b", re.IGNORECASE)

_IN_N = re.compile(r"\bin\s+(\d{1,3})\s+(day|days|week|weeks|hour|hours)\b", re.IGNORECASE)

_RELATIVE_WORDS = (
    "tomorrow", "today", "tonight", "yesterday", "this week", "next week",
    "this month", "next month", "this weekend", "this evening",
    "this morning", "this afternoon",
)

_DEADLINE_RE = re.compile(
    r"\b(" + "|".join(DEADLINE_PHRASES) + r")\b",
    re.IGNORECASE,
)

_EVENT_RE = re.compile(r"\b(" + "|".join(EVENT_PHRASES) + r")\b", re.IGNORECASE)

_RELATIVE_RE = re.compile(r"\b(" + "|".join(_RELATIVE_WORDS) + r")\b", re.IGNORECASE)


def parse_email_date(date_raw):
    """Parse an RFC 2822 Date header into an aware datetime, or None."""
    if not date_raw:
        return None

    try:
        parsed = parsedate_to_datetime(date_raw)
    except (TypeError, ValueError):
        return None

    if parsed is None:
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed


def parse_explicit_date(phrase):
    """Normalize a day + month + year date to ISO.

    Returns None for anything less precise than that, so a partial date
    never turns into a false exact date.
    """
    match = _EXPLICIT_ISO.search(phrase)

    if match:
        year, month, day = match.groups()
    else:
        match = _EXPLICIT_DAY_MONTH_YEAR.search(phrase)

        if match:
            day, month_name, year = match.groups()
            month = MONTHS[month_name.lower()]
        else:
            match = _EXPLICIT_MONTH_DAY_YEAR.search(phrase)

            if not match:
                return None

            month_name, day, year = match.groups()
            month = MONTHS[month_name.lower()]

    try:
        return datetime(int(year), int(month), int(day)).date().isoformat()
    except (TypeError, ValueError):
        return None


def resolve_relative_phrase(phrase, reference=None):
    """Resolve a relative phrase against a reference datetime.

    With no reference there is nothing trustworthy to resolve against, so
    None is returned and the caller keeps the raw phrase.
    """
    if reference is None:
        return None

    lowered = phrase.strip().lower()

    if lowered == "tomorrow":
        return (reference + timedelta(days=1)).date().isoformat()

    if lowered == "today":
        return reference.date().isoformat()

    if lowered == "yesterday":
        return (reference - timedelta(days=1)).date().isoformat()

    if lowered in {"tonight", "this morning", "this afternoon", "this evening"}:
        return reference.date().isoformat()

    match = _IN_N.search(lowered)

    if match:
        amount = int(match.group(1))
        unit = match.group(2).rstrip("s")

        if unit == "day":
            return (reference + timedelta(days=amount)).date().isoformat()

        if unit == "week":
            return (reference + timedelta(weeks=amount)).date().isoformat()

        return None

    match = _WEEKDAY_PHRASE.search(lowered)

    if not match:
        return None

    qualifier, weekday = match.group(1).lower(), WEEKDAYS[match.group(2).lower()]

    if qualifier in {"this"}:
        offset = 0
    elif qualifier in {"next", "coming"}:
        offset = 1
    else:
        # "by Friday" / "before Friday" without a year is too soft to pin.
        return None

    delta = (weekday - reference.weekday()) % 7

    return (reference + timedelta(days=offset * 7 + delta)).date().isoformat()


def _context(text, start, end, width=50):
    left = max(0, start - width)
    right = min(len(text), end + width // 2)
    return text[left:right].strip()


def _nearest_date_in_window(text, start, end, window=45):
    """Find an explicit date close to a keyword match, preferring the right."""
    left = max(0, start - window)
    right = min(len(text), end + window)

    matches = list(_EXPLICIT_ISO.finditer(text, left, right))
    matches += list(_EXPLICIT_DAY_MONTH_YEAR.finditer(text, left, right))
    matches += list(_EXPLICIT_MONTH_DAY_YEAR.finditer(text, left, right))

    if not matches:
        return None

    return min(matches, key=lambda m: abs(m.end() - start))


def extract_date_signals(text, reference=None):
    """Find deadline phrases, relative phrases and dates in a body.

    Signals are deduplicated by (kind, raw_text) so the same phrase found
    by two rules is reported once.
    """
    if not text:
        return []

    signals = []
    seen = set()

    def add(kind, raw_text, normalized, is_relative, start, end):
        key = (kind, raw_text.lower())

        if key in seen:
            return

        seen.add(key)

        signals.append(
            DateSignal(
                raw_text=raw_text,
                kind=kind,
                normalized_date=normalized,
                is_relative=is_relative,
                context=_context(text, start, end),
            )
        )

    for match in _DEADLINE_RE.finditer(text):
        start, end = match.span()
        phrase = match.group(0)
        nearby = _nearest_date_in_window(text, start, end)
        normalized = parse_explicit_date(nearby.group(0)) if nearby else None

        if normalized is None:
            relative = _RELATIVE_RE.search(text, start, min(len(text), end + 20))
            normalized = resolve_relative_phrase(relative.group(0), reference) if relative else None
            is_relative = normalized is not None
        else:
            is_relative = False

        add("deadline", phrase, normalized, is_relative, start, end)

    for match in _RELATIVE_RE.finditer(text):
        start, end = match.span()
        phrase = match.group(0)
        add(
            "relative_date",
            phrase,
            resolve_relative_phrase(phrase, reference),
            True,
            start,
            end,
        )

    for match in _WEEKDAY_PHRASE.finditer(text):
        start, end = match.span()
        phrase = match.group(0)
        add(
            "weekday",
            phrase,
            resolve_relative_phrase(phrase, reference),
            True,
            start,
            end,
        )

    for match in _BARE_WEEKDAY.finditer(text):
        start, end = match.span()
        add("weekday_mentioned", match.group(0), None, True, start, end)

    for pattern in (_EXPLICIT_ISO, _EXPLICIT_DAY_MONTH_YEAR, _EXPLICIT_MONTH_DAY_YEAR):
        for match in pattern.finditer(text):
            start, end = match.span()
            add("exact_date", match.group(0), parse_explicit_date(match.group(0)), False, start, end)

    for match in _PARTIAL_MONTH_DAY.finditer(text):
        start, end = match.span()
        add("partial_date", match.group(0), None, True, start, end)

    for match in _AMBIGUOUS_NUMERIC.finditer(text):
        start, end = match.span()
        add("ambiguous_numeric_date", match.group(0), None, True, start, end)

    return signals


def has_event_signal(text):
    """True when the body mentions something event-shaped."""
    if not text:
        return False

    return bool(_EVENT_RE.search(text))


def deadline_signals(signals):
    """Filter a signal list down to deadline-flavoured entries."""
    return [signal for signal in signals if signal.kind == "deadline"]
