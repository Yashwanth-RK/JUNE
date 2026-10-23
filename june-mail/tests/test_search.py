"""Tests for search and filtering over ThreadRecords.

Uses the same synthetic pipeline service as test_pipeline so nothing
touches Gmail.
"""

from app import pipeline, search
from tests.test_pipeline import FakeService, sample_service
from tests.fixtures import make_raw_message, make_text_payload, sample_hackathon_body


def _threads():
    threads, _ = pipeline.run_pipeline(service=sample_service())
    return threads


class TestMatchesText:

    def test_empty_query_matches_everything(self):
        threads = _threads()

        for thread in threads:
            assert search.matches_text(thread, "") is True
            assert search.matches_text(thread, None) is True

    def test_subject_match(self):
        threads = _threads()
        target = [t for t in threads if "workshop" in t.subject.lower()][0]

        assert search.matches_text(target, "workshop") is True

    def test_body_match(self):
        threads = _threads()
        target = [t for t in threads if "register at" in t.body.lower()][0]

        assert search.matches_text(target, "register") is True

    def test_sender_match(self):
        threads = _threads()
        target = threads[0]
        sender_local = target.senders[0].split("@")[0] if target.senders else ""

        if sender_local:
            assert search.matches_text(target, sender_local) is True

    def test_link_url_match(self):
        threads = _threads()
        target = [t for t in threads if t.links][0]
        snippet = target.links[0].url[:10]

        assert search.matches_text(target, snippet) is True

    def test_no_match_returns_false(self):
        threads = _threads()

        for thread in threads:
            assert search.matches_text(thread, "zzz-no-such-text-zzz") is False

    def test_case_insensitive(self):
        threads = _threads()
        target = threads[0]

        assert search.matches_text(target, target.subject.upper()) is True


class TestMatchesCategory:

    def test_empty_category_matches_all(self):
        threads = _threads()

        for thread in threads:
            assert search.matches_category(thread, "") is True
            assert search.matches_category(thread, None) is True

    def test_exact_category_match(self):
        threads = _threads()
        categories = {t.category for t in threads}

        for category in categories:
            matching = [t for t in threads if search.matches_category(t, category)]

            assert all(t.category == category for t in matching)
            assert len(matching) >= 1

    def test_wrong_category_excluded(self):
        threads = _threads()
        existing = threads[0].category
        other = "not-a-real-category" if existing != "not-a-real-category" else "also-fake"

        for thread in threads:
            assert search.matches_category(thread, other) is False


class TestMatchesFeatures:

    def test_none_flags_match_all(self):
        threads = _threads()

        for thread in threads:
            assert search.matches_features(thread) is True

    def test_has_deadline_true(self):
        threads = _threads()
        result = search.filter_threads(threads, has_deadline=True)

        assert all(t.features.has_deadline for t in result)

    def test_has_deadline_false(self):
        threads = _threads()
        result = search.filter_threads(threads, has_deadline=False)

        assert all(not t.features.has_deadline for t in result)

    def test_has_action_true(self):
        threads = _threads()
        result = search.filter_threads(threads, has_action=True)

        assert all(t.features.has_action for t in result)

    def test_has_attachment_true(self):
        threads = _threads()
        result = search.filter_threads(threads, has_attachment=True)

        assert all(t.features.has_attachment for t in result)

    def test_has_link_true(self):
        threads = _threads()
        result = search.filter_threads(threads, has_link=True)

        assert all(t.features.has_any_link for t in result)


class TestFilterThreads:

    def test_no_criteria_returns_all(self):
        threads = _threads()

        assert len(search.filter_threads(threads)) == len(threads)

    def test_query_and_category_are_anded(self):
        threads = _threads()
        category = threads[0].category
        subject_word = threads[0].subject.split()[0].lower()

        result = search.filter_threads(threads, query=subject_word, category=category)

        for thread in result:
            assert thread.category == category

    def test_deadline_and_action_combined(self):
        threads = _threads()
        result = search.filter_threads(threads, has_deadline=True, has_action=True)

        for thread in result:
            assert thread.features.has_deadline
            assert thread.features.has_action

    def test_impossible_combination_returns_empty(self):
        threads = _threads()
        result = search.filter_threads(
            threads,
            has_deadline=True,
            has_attachment=True,
            query="zzz-no-such-text-zzz",
        )

        assert result == []

    def test_result_is_subset_of_input(self):
        threads = _threads()
        result = search.filter_threads(threads, query="workshop")

        assert set(id(t) for t in result) <= set(id(t) for t in threads)


class TestHasAnyFilter:

    def test_no_criteria(self):
        assert search.has_any_filter() is False

    def test_query_only(self):
        assert search.has_any_filter(query="x") is True

    def test_category_only(self):
        assert search.has_any_filter(category="work") is True

    def test_deadline_flag(self):
        assert search.has_any_filter(has_deadline=True) is True

    def test_action_flag(self):
        assert search.has_any_filter(has_action=True) is True

    def test_attachment_flag(self):
        assert search.has_any_filter(has_attachment=True) is True

    def test_link_flag(self):
        assert search.has_any_filter(has_link=True) is True


class TestMainSearchFlags:

    def test_parser_accepts_search(self):
        from app import main

        args = main.build_parser().parse_args(["-s", "workshop"])

        assert args.query == "workshop"

    def test_parser_accepts_category(self):
        from app import main

        args = main.build_parser().parse_args(["-c", "hackathon"])

        assert args.category == "hackathon"

    def test_parser_accepts_deadline_flag(self):
        from app import main

        args = main.build_parser().parse_args(["-d"])

        assert args.deadline is True

    def test_parser_accepts_action_flag(self):
        from app import main

        args = main.build_parser().parse_args(["-a"])

        assert args.action is True

    def test_parser_accepts_has_attachment(self):
        from app import main

        args = main.build_parser().parse_args(["--has-attachment"])

        assert args.has_attachment is True

    def test_parser_accepts_has_link(self):
        from app import main

        args = main.build_parser().parse_args(["--has-link"])

        assert args.has_link is True

    def test_main_filters_output(self, monkeypatch, tmp_path, capsys):
        from app import main

        threads, result = pipeline.run_pipeline(service=sample_service())

        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        target = tmp_path / "out.json"

        exit_code = main.main([
            "--no-write", "--output", str(target), "-q",
            "--search", "workshop",
        ])

        assert exit_code == 0
        assert "Filtered out" in capsys.readouterr().out

    def test_main_no_filter_prints_no_filtered_line(
        self, monkeypatch, capsys
    ):
        from app import main

        threads, result = pipeline.run_pipeline(service=sample_service())

        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        main.main(["--no-write", "-q"])

        assert "Filtered out" not in capsys.readouterr().out
