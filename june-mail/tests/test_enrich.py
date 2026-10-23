"""Tests for the optional Ollama AI enrichment layer.

Uses a fake HTTP session so nothing here needs a running Ollama server
or network access.
"""

import json

from app import enrich
from app import pipeline
from app.models import AIFeatures, ThreadRecord
from tests.test_pipeline import FakeService, sample_service


# -- fakes -------------------------------------------------------------


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise OSError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class FakeSession:
    """Records requests and returns canned replies."""

    def __init__(self, replies):
        self._replies = list(replies)
        self.requests = []

    def post(self, url, json=None, timeout=None):
        self.requests.append({"url": url, "json": json, "timeout": timeout})

        if not self._replies:
            return FakeResponse({"message": {"content": "{}"}}, status_code=500)

        return FakeResponse(self._replies.pop(0))


def make_enricher(reply_content, model="test-model"):
    session = FakeSession([{"message": {"content": reply_content}}])
    return enrich.OllamaEnricher(model=model, session=session), session


def sample_reply(**overrides):
    data = {
        "sentiment": "positive",
        "urgency": "medium",
        "summary": "Workshop registration open.",
        "topics": ["workshop", "coding"],
        "action_required": True,
    }
    data.update(overrides)
    return json.dumps(data)


def _thread():
    threads, _ = pipeline.run_pipeline(service=sample_service())
    return threads[0]


# -- parse_reply -------------------------------------------------------


class TestParseReply:

    def test_valid_reply(self):
        e, _ = make_enricher(sample_reply())
        ai = e.parse_reply(sample_reply(), model=e.model)

        assert ai.sentiment == "positive"
        assert ai.urgency == "medium"
        assert ai.summary == "Workshop registration open."
        assert ai.topics == ["workshop", "coding"]
        assert ai.action_required is True
        assert ai.model == "test-model"

    def test_strips_markdown_fences(self):
        e, _ = make_enricher("")
        raw = "```json\n" + sample_reply() + "\n```"
        ai = e.parse_reply(raw)

        assert ai.sentiment == "positive"

    def test_empty_reply_raises(self):
        e, _ = make_enricher("")
        try:
            e.parse_reply("")
            assert False, "should have raised"
        except enrich.EnrichmentError:
            pass

    def test_non_json_raises(self):
        e, _ = make_enricher("")
        try:
            e.parse_reply("I am not JSON")
            assert False, "should have raised"
        except enrich.EnrichmentError:
            pass

    def test_non_object_json_raises(self):
        e, _ = make_enricher("")
        try:
            e.parse_reply("[1,2,3]")
            assert False, "should have raised"
        except enrich.EnrichmentError:
            pass

    def test_invalid_sentiment_becomes_unknown(self):
        e, _ = make_enricher("")
        ai = e.parse_reply(sample_reply(sentiment="excited"))

        assert ai.sentiment == "unknown"

    def test_invalid_urgency_becomes_unknown(self):
        e, _ = make_enricher("")
        ai = e.parse_reply(sample_reply(urgency="asap"))

        assert ai.urgency == "unknown"

    def test_non_bool_action_becomes_none(self):
        e, _ = make_enricher("")
        ai = e.parse_reply(sample_reply(action_required="yes"))

        assert ai.action_required is None

    def test_topics_capped_at_five(self):
        e, _ = make_enricher("")
        ai = e.parse_reply(sample_reply(topics=list("abcdefghij")))

        assert len(ai.topics) == 5

    def test_non_list_topics_wrapped(self):
        e, _ = make_enricher("")
        ai = e.parse_reply(sample_reply(topics="single"))

        assert ai.topics == ["single"]

    def test_missing_fields_get_defaults(self):
        e, _ = make_enricher("")
        ai = e.parse_reply("{}")

        assert ai.sentiment == "unknown"
        assert ai.urgency == "unknown"
        assert ai.summary == ""
        assert ai.topics == []
        assert ai.action_required is None


# -- build_user_prompt -------------------------------------------------


class TestBuildUserPrompt:

    def test_includes_subject_and_body(self):
        thread = _thread()
        prompt = enrich.OllamaEnricher.build_user_prompt(thread)

        assert thread.subject in prompt
        assert "Category:" in prompt

    def test_truncates_long_body(self):
        thread = ThreadRecord(thread_id="t", body="x" * 5000)
        prompt = enrich.OllamaEnricher.build_user_prompt(thread)

        assert "x" * 3000 not in prompt

    def test_empty_body_placeholder(self):
        thread = ThreadRecord(thread_id="t", body="")
        prompt = enrich.OllamaEnricher.build_user_prompt(thread)

        assert "(empty)" in prompt


# -- chat / HTTP -------------------------------------------------------


class TestChat:

    def test_posts_to_api_chat(self):
        e, session = make_enricher(sample_reply())

        e.chat("sys", "usr")

        assert session.requests[0]["url"].endswith("/api/chat")
        assert session.requests[0]["json"]["stream"] is False
        assert session.requests[0]["json"]["format"] == "json"

    def test_messages_include_system_and_user(self):
        e, session = make_enricher(sample_reply())

        e.chat("sys-prompt", "user-prompt")

        messages = session.requests[0]["json"]["messages"]
        assert messages[0] == {"role": "system", "content": "sys-prompt"}
        assert messages[1] == {"role": "user", "content": "user-prompt"}

    def test_returns_message_content(self):
        e, _ = make_enricher(sample_reply())

        assert e.chat("s", "u") == sample_reply()

    def test_http_error_raises(self):
        session = FakeSession([])
        e = enrich.OllamaEnricher(session=session)

        try:
            e.chat("s", "u")
            assert False, "should have raised"
        except OSError:
            pass


# -- enrich_thread / enrich_threads ------------------------------------


class TestEnrichThread:

    def test_sets_ai_field(self):
        e, _ = make_enricher(sample_reply())
        thread = _thread()

        result = e.enrich_thread(thread)

        assert result is not None
        assert thread.ai is not None
        assert thread.ai.sentiment == "positive"
        assert thread.ai.model == "test-model"
        assert thread.ai.enriched_at != ""

    def test_failure_leaves_ai_none(self):
        session = FakeSession([])
        e = enrich.OllamaEnricher(session=session)
        thread = _thread()

        result = e.enrich_thread(thread)

        assert result is None
        assert thread.ai is None

    def test_does_not_touch_deterministic_fields(self):
        e, _ = make_enricher(sample_reply())
        thread = _thread()
        original_category = thread.category
        original_deadline = thread.features.has_deadline

        e.enrich_thread(thread)

        assert thread.category == original_category
        assert thread.features.has_deadline == original_deadline

    def test_enrich_threads_counts_successes(self):
        session = FakeSession([
            {"message": {"content": sample_reply()}} for _ in range(5)
        ])
        e = enrich.OllamaEnricher(model="test-model", session=session)
        threads, _ = pipeline.run_pipeline(service=sample_service())

        count = e.enrich_threads(threads)

        assert count == len(threads)
        assert all(t.ai is not None for t in threads)


# -- AIFeatures / serialization ----------------------------------------


class TestAIFeaturesSerialization:

    def test_to_dict(self):
        ai = AIFeatures(sentiment="positive", urgency="low", summary="s")
        data = ai.to_dict()

        assert data["sentiment"] == "positive"
        assert data["urgency"] == "low"
        assert data["summary"] == "s"

    def test_thread_to_dict_includes_ai(self):
        thread = _thread()
        thread.ai = AIFeatures(sentiment="neutral")

        data = thread.to_dict()

        assert data["ai"]["sentiment"] == "neutral"

    def test_thread_to_dict_ai_none(self):
        thread = _thread()

        data = thread.to_dict()

        assert data["ai"] is None

    def test_thread_dict_is_json_serializable_with_ai(self):
        e, _ = make_enricher(sample_reply())
        thread = _thread()
        e.enrich_thread(thread)

        json.dumps(thread.to_dict())


# -- main CLI flags -----------------------------------------------------


class TestMainAIFlags:

    def test_parser_accepts_ai(self):
        from app import main

        args = main.build_parser().parse_args(["--ai"])

        assert args.ai is True

    def test_parser_accepts_ollama_model(self):
        from app import main

        args = main.build_parser().parse_args(["--ollama-model", "mistral"])

        assert args.ollama_model == "mistral"

    def test_parser_accepts_ollama_host(self):
        from app import main

        args = main.build_parser().parse_args(["--ollama-host", "http://x:1"])

        assert args.ollama_host == "http://x:1"

    def test_main_runs_without_ai_by_default(self, monkeypatch, capsys):
        from app import main

        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        exit_code = main.main(["--no-write", "-q"])

        assert exit_code == 0
        assert "AI enriched" not in capsys.readouterr().out

    def test_main_reports_enrichment_count(
        self, monkeypatch, capsys, tmp_path
    ):
        from app import main

        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        fake = FakeSession([{"message": {"content": sample_reply()}}] * 10)
        monkeypatch.setattr(
            enrich.OllamaEnricher, "__init__",
            lambda self, host=None, model=None, timeout=60.0, session=fake: None,
        )

        exit_code = main.main(["--no-write", "-q", "--ai"])

        assert exit_code == 0
        assert "AI enriched" in capsys.readouterr().out
