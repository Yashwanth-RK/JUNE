"""Tests for date and deadline detection.

The central rule under test: ambiguity is preserved, never guessed.
"""

from datetime import datetime, timedelta, timezone

from app import dates
from app.models import DateSignal


class TestParseExplicitDate:

    def test_day_month_year(self):
        assert dates.parse_explicit_date("15 March 2026") == "2026-03-15"

    def test_day_month_year_with_ordinal_suffix(self):
        assert dates.parse_explicit_date("1st March 2026") == "2026-03-01"

    def test_month_name_day_year(self):
        assert dates.parse_explicit_date("March 15, 2026") == "2026-03-15"

    def test_iso_date(self):
        assert dates.parse_explicit_date("2026-03-15") == "2026-03-15"

    def test_abbreviated_month(self):
        assert dates.parse_explicit_date("15 Mar 2026") == "2026-03-15"

    def test_returns_none_without_year(self):
        assert dates.parse_explicit_date("15 March") is None

    def test_returns_none_for_no_date(self):
        assert dates.parse_explicit_date("no date here") is None

    def test_invalid_date_is_none(self):
        assert dates.parse_explicit_date("32 March 2026") is None

    def test_ambiguous_numeric_is_not_normalized(self):
        assert dates.parse_explicit_date("15/03/2026") is None


class TestParseEmailDate:

    def test_parses_rfc2822(self):
        parsed = dates.parse_email_date("Mon, 12 Jan 2026 09:00:00 +0000")

        assert parsed is not None
        assert (parsed.year, parsed.month, parsed.day) == (2026, 1, 12)

    def test_naive_date_gets_utc(self):
        parsed = dates.parse_email_date("12 Jan 2026 09:00:00")

        assert parsed.tzinfo is not None

    def test_empty_returns_none(self):
        assert dates.parse_email_date("") is None

    def test_garbage_returns_none(self):
        assert dates.parse_email_date("not a date") is None


class TestResolveRelativePhrase:

    reference = datetime(2026, 1, 12, 9, 0, tzinfo=timezone.utc)

    def test_tomorrow(self):
        assert dates.resolve_relative_phrase("tomorrow", self.reference) == "2026-01-13"

    def test_today(self):
        assert dates.resolve_relative_phrase("today", self.reference) == "2026-01-12"

    def test_yesterday(self):
        assert dates.resolve_relative_phrase("yesterday", self.reference) == "2026-01-11"

    def test_this_friday(self):
        result = dates.resolve_relative_phrase("this Friday", self.reference)

        assert result == "2026-01-16"

    def test_next_friday_moves_a_week(self):
        result = dates.resolve_relative_phrase("next Friday", self.reference)

        assert result == "2026-01-23"

    def test_next_monday_when_reference_is_monday(self):
        reference = datetime(2026, 1, 12, 9, 0, tzinfo=timezone.utc)

        result = dates.resolve_relative_phrase("next Monday", reference)

        assert result == "2026-01-19"

    def test_in_three_days(self):
        result = dates.resolve_relative_phrase("in 3 days", self.reference)

        assert result == "2026-01-15"

    def test_in_two_weeks(self):
        result = dates.resolve_relative_phrase("in 2 weeks", self.reference)

        assert result == "2026-01-26"

    def test_vague_week_returns_none(self):
        assert dates.resolve_relative_phrase("this week", self.reference) is None

    def test_bare_weekday_is_not_resolved(self):
        assert dates.resolve_relative_phrase("by Friday", self.reference) is None

    def test_no_reference_returns_none(self):
        assert dates.resolve_relative_phrase("tomorrow", None) is None


class TestExtractDateSignals:

    reference = datetime(2026, 1, 12, 9, 0, tzinfo=timezone.utc)

    def test_finds_deadline_phrase(self):
        found = dates.extract_date_signals(
            "The deadline is 15 March 2026 for all entries.",
            self.reference,
        )

        deadlines = dates.deadline_signals(found)

        assert any(d.raw_text.lower() == "deadline" for d in deadlines)

    def test_deadline_binds_nearby_explicit_date(self):
        found = dates.extract_date_signals(
            "Last date to register is 10 March 2026.",
            self.reference,
        )

        deadlines = dates.deadline_signals(found)

        assert deadlines[0].normalized_date == "2026-03-10"

    def test_deadline_with_relative_date_stays_relative(self):
        found = dates.extract_date_signals(
            "Submit by tomorrow please.",
            self.reference,
        )

        deadlines = dates.deadline_signals(found)

        assert deadlines[0].is_relative is True

    def test_deadline_without_any_date_has_no_normalized_value(self):
        found = dates.extract_date_signals("The deadline is coming soon.", self.reference)

        deadlines = dates.deadline_signals(found)

        assert deadlines[0].normalized_date is None

    def test_submit_by_phrase_is_a_deadline(self):
        found = dates.extract_date_signals("Submit by 20 March 2026.", self.reference)

        assert dates.deadline_signals(found)

    def test_applications_close_phrase(self):
        found = dates.extract_date_signals("Applications close 5 March 2026.", self.reference)

        assert dates.deadline_signals(found)

    def test_ambiguous_numeric_date_kept_raw(self):
        found = dates.extract_date_signals("Submit by 15/03/2026.", self.reference)

        signals = [s for s in found if s.kind == "ambiguous_numeric_date"]

        assert signals
        assert signals[0].normalized_date is None
        assert signals[0].raw_text == "15/03/2026"

    def test_exact_date_recorded_with_normalized_value(self):
        found = dates.extract_date_signals("Event on 2026-04-02 at noon.", self.reference)

        exact = [s for s in found if s.kind == "exact_date"]

        assert exact[0].normalized_date == "2026-04-02"

    def test_tomorrow_recorded_as_relative_date(self):
        found = dates.extract_date_signals("Submit tomorrow.", self.reference)

        relative = [s for s in found if s.kind == "relative_date"]

        assert relative[0].normalized_date == "2026-01-13"
        assert relative[0].is_relative is True

    def test_duplicate_phrases_deduplicated(self):
        found = dates.extract_date_signals(
            "Deadline soon. Deadline soon.", self.reference
        )

        deadline_phrases = [d.raw_text for d in dates.deadline_signals(found)]

        assert len(deadline_phrases) == len(set(p.lower() for p in deadline_phrases))

    def test_empty_text(self):
        assert dates.extract_date_signals("", self.reference) == []

    def test_no_reference_leaves_relative_unresolved(self):
        found = dates.extract_date_signals("Submit tomorrow.", None)

        relative = [s for s in found if s.kind == "relative_date"]

        assert relative[0].normalized_date is None

    def test_context_is_recorded(self):
        found = dates.extract_date_signals(
            "Please note the deadline is 15 March 2026 for entries.",
            self.reference,
        )

        assert found[0].context


class TestHasEventSignal:

    def test_detects_event_word(self):
        assert dates.has_event_signal("Join our workshop session") is True

    def test_no_event_word(self):
        assert dates.has_event_signal("Your invoice is ready") is False

    def test_empty_text(self):
        assert dates.has_event_signal("") is False


class TestDeadlineSignals:

    def test_filters_to_deadlines_only(self):
        signals = [
            DateSignal(raw_text="deadline", kind="deadline"),
            DateSignal(raw_text="tomorrow", kind="relative_date"),
        ]

        assert len(dates.deadline_signals(signals)) == 1
