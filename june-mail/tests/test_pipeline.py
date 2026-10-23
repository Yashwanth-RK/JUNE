"""Tests for structured serialization and pipeline output.

The pipeline is exercised with synthetic messages through an injected
fake service, so nothing here touches Gmail.
"""

import json
import os

from app import pipeline, threading
from tests.fixtures import (
    make_message,
    make_raw_message,
    make_text_payload,
    sample_event_thread_body,
    sample_hackathon_body,
)


class FakeMessages:
    """
    Minimal stand-in for the Gmail messages collection.

    Mirrors the real API shape: service.users().messages() returns a
    resource whose list()/get() return objects with .execute().
    """

    def __init__(self, raw_messages):
        self._raw = {item["id"]: item for item in raw_messages}
        self.requested = []

    def list(self, userId, labelIds, maxResults, q=None, **kwargs):
        self.requested.append((list(labelIds), maxResults, q))

        messages = list(self._raw)

        class Result:
            def execute(inner_self):
                return {"messages": [{"id": key} for key in messages]}

        return Result()

    def get(self, userId, id, format):
        message = self._raw[id]

        class Result:
            def execute(inner_self):
                return message

        return Result()


class FakeUsers:
    def __init__(self, raw_messages):
        self._messages = FakeMessages(raw_messages)

    def messages(self):
        return self._messages


class FakeService:
    def __init__(self, raw_messages):
        self._users = FakeUsers(raw_messages)

    @property
    def messages_resource(self):
        return self._users._messages

    def users(self):
        return self._users


def sample_service():
    raw = [
        make_raw_message(
            "m1", "t1",
            make_text_payload(sample_event_thread_body(), subject="Workshop registration"),
            internal_date="1768218000000",
        ),
        make_raw_message(
            "m2", "t1",
            make_text_payload("Looking forward to it.", subject="Re: Workshop registration"),
            internal_date="1768221600000",
        ),
        make_raw_message(
            "m3", "t2",
            make_text_payload(sample_hackathon_body(), subject="Hackathon 2026"),
            internal_date="1768304400000",
        ),
    ]

    return FakeService(raw)


class TestThreadRecordSerialization:

    def test_to_dict_is_json_serializable(self):
        record = threading.build_thread_record(
            "t1",
            [make_message("m1", "t1", sample_event_thread_body())],
        )

        json.dumps(record.to_dict())

    def test_to_dict_has_required_keys(self):
        record = threading.build_thread_record(
            "t1", [make_message("m1", "t1", "body")],
        )

        data = record.to_dict()

        for key in (
            "thread_id", "message_ids", "subject", "senders", "latest_sender",
            "dates", "latest_date", "body", "links", "attachments_present",
            "labels", "message_count", "category", "actions", "dates_found",
            "features", "messages",
        ):
            assert key in data

    def test_nested_signals_are_dicts(self):
        record = threading.build_thread_record(
            "t1", [make_message("m1", "t1", sample_event_thread_body())],
        )

        data = record.to_dict()

        assert isinstance(data["features"], dict)
        assert isinstance(data["links"][0], dict)
        assert isinstance(data["messages"][0], dict)

    def test_features_are_present_and_factual(self):
        record = threading.build_thread_record(
            "t1", [make_message("m1", "t1", sample_event_thread_body())],
        )

        features = record.to_dict()["features"]

        assert features["has_deadline"] is True
        assert features["has_action"] is True
        assert "score" not in features
        assert "is_important" not in features

    def test_round_trips_through_json(self):
        record = threading.build_thread_record(
            "t1", [make_message("m1", "t1", "round trip body")],
        )

        restored = json.loads(json.dumps(record.to_dict()))

        assert restored["thread_id"] == "t1"
        assert restored["body"] == record.body


class TestRunPipeline:

    def test_groups_two_messages_into_one_thread(self):
        threads, result = pipeline.run_pipeline(service=sample_service())

        assert result.message_count == 3
        assert result.thread_count == 2

    def test_result_counts(self):
        threads, result = pipeline.run_pipeline(service=sample_service())

        assert result.deadline_count >= 1
        assert result.action_count >= 1
        assert result.link_count >= 1

    def test_category_histogram_populated(self):
        threads, result = pipeline.run_pipeline(service=sample_service())

        assert result.category_counts
        assert sum(result.category_counts.values()) == result.thread_count

    def test_threads_carry_records(self):
        threads, result = pipeline.run_pipeline(service=sample_service())

        assert all(thread.thread_id for thread in threads)
        assert all(thread.message_count >= 1 for thread in threads)

    def test_empty_service_yields_nothing(self):
        threads, result = pipeline.run_pipeline(service=FakeService([]))

        assert threads == []
        assert result.message_count == 0
        assert result.thread_count == 0

    def test_is_deterministic(self):
        first, _ = pipeline.run_pipeline(service=sample_service())
        second, _ = pipeline.run_pipeline(service=sample_service())

        assert [t.thread_id for t in first] == [t.thread_id for t in second]
        assert [t.subject for t in first] == [t.subject for t in second]

    def test_max_results_is_passed_through(self):
        service = sample_service()

        pipeline.run_pipeline(max_results=5, service=service)

        assert service.messages_resource.requested[0][1] == 5


class TestBuildDocument:

    def test_document_shape(self):
        threads, result = pipeline.run_pipeline(service=sample_service())

        document = pipeline.build_document(
            threads, generated_at=result.generated_at, max_results=10
        )

        assert document["schema_version"] == pipeline.SCHEMA_VERSION
        assert document["thread_count"] == 2
        assert len(document["threads"]) == 2

    def test_document_is_json_serializable(self):
        threads, result = pipeline.run_pipeline(service=sample_service())

        document = pipeline.build_document(threads)

        json.dumps(document)


class TestWriteOutput:

    def test_writes_file(self, tmp_path):
        threads, result = pipeline.run_pipeline(service=sample_service())

        target = tmp_path / "nested" / "processed.json"

        written = pipeline.write_output(threads, output_path=str(target))

        assert os.path.exists(written)

    def test_written_json_parses(self, tmp_path):
        threads, result = pipeline.run_pipeline(service=sample_service())

        target = tmp_path / "processed.json"

        pipeline.write_output(threads, output_path=str(target))

        with open(target, encoding="utf-8") as handle:
            document = json.load(handle)

        assert document["thread_count"] == 2

    def test_written_file_contains_thread_bodies(self, tmp_path):
        threads, result = pipeline.run_pipeline(service=sample_service())

        target = tmp_path / "processed.json"

        pipeline.write_output(threads, output_path=str(target))

        with open(target, encoding="utf-8") as handle:
            text = handle.read()

        assert "Workshop registration" in text


class TestSummarize:

    def test_summary_has_expected_lines(self):
        threads, result = pipeline.run_pipeline(service=sample_service())

        text = "\n".join(pipeline.summarize(result))

        assert "Processed 3 messages" in text
        assert "Grouped into 2 threads" in text
        assert "Extracted 2 structured records" in text
        assert "Deadlines found:" in text
        assert "Actions found:" in text
        assert "Links found:" in text

    def test_summary_does_not_dump_bodies(self):
        threads, result = pipeline.run_pipeline(service=sample_service())

        text = "\n".join(pipeline.summarize(result))

        assert "Register at" not in text
        assert "Submit your project" not in text

    def test_empty_summary(self):
        _, result = pipeline.run_pipeline(service=FakeService([]))

        text = "\n".join(pipeline.summarize(result))

        assert "Processed 0 messages" in text


class TestPrintThreadOverview:

    def test_overview_excludes_bodies(self, capsys):
        threads, result = pipeline.run_pipeline(service=sample_service())

        pipeline.print_thread_overview(threads)

        captured = capsys.readouterr().out

        assert "Register at" not in captured
        assert "Submit your project" not in captured
        assert "Thread overview" in captured

    def test_overview_handles_empty(self, capsys):
        pipeline.print_thread_overview([])

        assert "No threads" in capsys.readouterr().out
