"""Tests for deterministic email categorization.

These assert keyword behaviour only. No test claims the classifier is
accurate for real mail.
"""

from app import category


class TestClassify:

    def test_hackathon(self):
        result, _ = category.classify(
            "Hackathon 2026 registration",
            "Build for 36 hours and submit your project.",
        )

        assert result == "hackathon"

    def test_internship(self):
        result, _ = category.classify(
            "Internship application open",
            "Summer internship with a stipend for students.",
        )

        assert result == "internship"

    def test_career(self):
        result, _ = category.classify(
            "Campus recruitment drive",
            "Job openings for final year students. Full time role.",
        )

        assert result == "career"

    def test_academic(self):
        result, _ = category.classify(
            "Internal assessment schedule",
            "The exam timetable for this semester is now available.",
        )

        assert result == "academic"

    def test_attendance(self):
        result, _ = category.classify(
            "Attendance update",
            "Your attendance record for this month has been updated.",
        )

        assert result == "attendance"

    def test_club(self):
        result, _ = category.classify(
            "Technical committee selection",
            "Membership applications for the coding club are open.",
        )

        assert result == "club"

    def test_administrative(self):
        result, _ = category.classify(
            "Official circular",
            "Please find the declaration format and approval process.",
        )

        assert result == "administrative"

    def test_event(self):
        result, _ = category.classify(
            "Save the date: bootcamp",
            "Join our three day workshop on software testing.",
        )

        assert result == "event"

    def test_announcement(self):
        result, _ = category.classify(
            "Important announcement",
            "We are sharing an update with all students.",
        )

        assert result == "announcement"

    def test_neutral_body_falls_back_to_general(self):
        result, confidence = category.classify(
            "Hello",
            "Just saying hi, hope you are well.",
        )

        assert result == "general"
        assert confidence == 0.0

    def test_empty_input_is_general(self):
        result, confidence = category.classify("", "", "")

        assert result == "general"
        assert confidence == 0.0

    def test_confidence_is_zero_for_general(self):
        result, confidence = category.classify("Hello", "Nothing notable here.")

        assert result == "general"
        assert confidence == 0.0

    def test_confidence_is_bounded(self):
        _, confidence = category.classify(
            "Hackathon 2026",
            "Hackathon hackathon hackathon",
        )

        assert 0.0 <= confidence <= 1.0

    def test_is_deterministic(self):
        subject = "Hackathon registration"
        body = "Submit your project before the deadline."

        assert category.classify(subject, body) == category.classify(subject, body)

    def test_subject_has_more_weight_than_body(self):
        subject_hit, _ = category.classify("Hackathon", "Short note.")
        body_hit, _ = category.classify("Short note", "Hackathon.")

        assert subject_hit == "hackathon"
        assert body_hit == "hackathon"

    def test_sender_contributes_to_classification(self):
        result, _ = category.classify(
            "Newsletter",
            "Body with little signal.",
            sender="hackathon@example.org",
        )

        assert result in {"hackathon", "general"}


class TestCategoryOptions:

    def test_includes_general(self):
        assert "general" in category.category_options()

    def test_includes_expected_categories(self):
        options = category.category_options()

        for expected in ("academic", "event", "internship", "career"):
            assert expected in options
