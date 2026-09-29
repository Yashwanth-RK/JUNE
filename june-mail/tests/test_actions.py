"""Tests for deterministic action detection."""

from app import actions


class TestExtractActions:

    def test_finds_register(self):
        found = actions.extract_actions("Register before the deadline closes.")

        assert "register" in {signal.verb for signal in found}

    def test_finds_multiple_verbs(self):
        found = actions.extract_actions(
            "Apply now, then upload your resume and confirm your attendance."
        )

        verbs = {signal.verb for signal in found}

        assert {"apply", "upload", "confirm", "attend"} <= verbs

    def test_finds_submit(self):
        assert "submit" in actions.action_verbs("Submit your project here.")

    def test_finds_join(self):
        assert "join" in actions.action_verbs("Join the meeting link.")

    def test_finds_fill_the_form(self):
        assert "form" in actions.action_verbs("Fill the form before you leave.")

    def test_records_matched_phrase(self):
        found = actions.extract_actions("Register at example.org")

        register = next(signal for signal in found if signal.verb == "register")

        assert register.phrase.lower() == "register"

    def test_records_context(self):
        found = actions.extract_actions(
            "Kindly register for the workshop using the link below."
        )

        register = next(signal for signal in found if signal.verb == "register")

        assert "kindly register" in register.context.lower()

    def test_no_actions_in_neutral_text(self):
        assert actions.extract_actions("Your invoice is ready to view.") == []

    def test_empty_text(self):
        assert actions.extract_actions("") == []

    def test_word_boundary_avoids_substring_false_positives(self):
        assert actions.extract_actions("unregistered paperwork") == []

    def test_case_insensitive(self):
        assert "register" in actions.action_verbs("REGISTER NOW")

    def test_results_are_deterministic(self):
        body = "Apply, register, submit and confirm your attendance."

        assert actions.action_verbs(body) == actions.action_verbs(body)

    def test_duplicate_verb_not_repeated_within_window(self):
        found = actions.extract_actions("register register register")

        assert len([s for s in found if s.verb == "register"]) == 1


class TestActionVerbs:

    def test_returns_sorted_distinct_verbs(self):
        assert actions.action_verbs("Apply now and submit") == ["apply", "submit"]

    def test_empty_text_returns_empty_list(self):
        assert actions.action_verbs("") == []
