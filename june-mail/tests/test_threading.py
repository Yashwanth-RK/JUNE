"""Tests for thread grouping and normalization.

All fixtures are synthetic. No Gmail access required.
"""

from datetime import datetime, timezone

from app import threading
from tests.fixtures import (
    make_message,
    make_raw_message,
    make_text_payload,
    sample_event_thread_body,
)

NOW = datetime(2026, 1, 12, 12, 0, tzinfo=timezone.utc)


class TestSortKey:

    def test_uses_internal_date_when_present(self):
        early = make_message("a", "t", internal_date="1000000")
        late = make_message("b", "t", internal_date="2000000")

        assert threading.sort_key(early) < threading.sort_key(late)

    def test_falls_back_to_date_header(self):
        message = make_message(
            "a", "t", internal_date="", date_raw="Mon, 12 Jan 2026 09:00:00 +0000"
        )

        assert threading.sort_key(message) > 0

    def test_missing_dates_sort_first(self):
        message = make_message("a", "t", internal_date="", date_raw="")

        assert threading.sort_key(message) == 0


class TestGroupByThread:

    def test_groups_by_thread_id(self):
        messages = [
            make_message("m1", "t1"),
            make_message("m2", "t2"),
            make_message("m3", "t1"),
        ]

        grouped = threading.group_by_thread(messages)

        assert len(grouped) == 2
        assert [m.message_id for m in grouped["t1"]] == ["m1", "m3"]

    def test_messages_are_ordered_oldest_first(self):
        messages = [
            make_message("m2", "t1", internal_date="2000000"),
            make_message("m1", "t1", internal_date="1000000"),
        ]

        grouped = threading.group_by_thread(messages)

        assert [m.message_id for m in grouped["t1"]] == ["m1", "m2"]

    def test_empty_input(self):
        assert threading.group_by_thread([]) == {}

    def test_missing_thread_id_falls_back_to_message_id(self):
        grouped = threading.group_by_thread([make_message("solo", "")])

        assert list(grouped.keys()) == ["solo"]


class TestBuildThreadRecord:

    def build(self, messages):
        return threading.build_thread_record("t1", messages, now=NOW)

    def test_single_message_thread(self):
        record = self.build([make_message("m1", "t1", "Hello there")])

        assert record.thread_id == "t1"
        assert record.message_count == 1
        assert record.reply_count == 0
        assert record.message_ids == ["m1"]

    def test_thread_of_three_messages(self):
        messages = [
            make_message("m1", "t1", "First", internal_date="1000000"),
            make_message("m2", "t1", "Second", internal_date="2000000"),
            make_message("m3", "t1", "Third", internal_date="3000000"),
        ]

        record = self.build(messages)

        assert record.message_count == 3
        assert record.reply_count == 2
        assert record.message_ids == ["m1", "m2", "m3"]

    def test_original_and_latest_sender(self):
        messages = [
            make_message(
                "m1", "t1", "First",
                sender="First Person <first@example.org>",
                internal_date="1000000",
            ),
            make_message(
                "m2", "t1", "Second",
                sender="Second Person <second@example.org>",
                internal_date="2000000",
            ),
        ]

        record = self.build(messages)

        assert record.original_sender.startswith("First Person")
        assert record.latest_sender.startswith("Second Person")

    def test_senders_are_deduplicated_in_order(self):
        messages = [
            make_message("m1", "t1", "a", sender="same@example.org", internal_date="1000000"),
            make_message("m2", "t1", "b", sender="same@example.org", internal_date="2000000"),
        ]

        record = self.build(messages)

        assert record.senders == ["same@example.org"]

    def test_latest_body_is_primary(self):
        messages = [
            make_message("m1", "t1", "older content", internal_date="1000000"),
            make_message("m2", "t1", "latest content", internal_date="2000000"),
        ]

        record = self.build(messages)

        assert record.body.startswith("latest content")

    def test_earlier_messages_are_retained_as_context(self):
        messages = [
            make_message("m1", "t1", "older context", internal_date="1000000"),
            make_message("m2", "t1", "latest reply", internal_date="2000000"),
        ]

        record = self.build(messages)

        assert "older context" in record.body

    def test_latest_date_is_from_last_message(self):
        messages = [
            make_message("m1", "t1", "a", date_raw="Mon, 12 Jan 2026 09:00:00 +0000"),
            make_message("m2", "t1", "b", date_raw="Mon, 12 Jan 2026 11:00:00 +0000"),
        ]

        record = self.build(messages)

        assert record.latest_date == "Mon, 12 Jan 2026 11:00:00 +0000"

    def test_reply_prefix_stripped_from_subject(self):
        messages = [
            make_message("m1", "t1", "a", subject="Workshop registration"),
            make_message("m2", "t1", "b", subject="Re: Workshop registration"),
        ]

        record = self.build(messages)

        assert record.subject == "Workshop registration"

    def test_attachment_flag(self):
        messages = [make_message("m1", "t1", "see attached", has_attachment=True)]

        record = self.build(messages)

        assert record.attachments_present is True
        assert record.attachment_count == 1

    def test_no_attachments_by_default(self):
        record = self.build([make_message("m1", "t1", "no attachment")])

        assert record.attachments_present is False

    def test_features_record_deadline_and_action(self):
        record = self.build([
            make_message(
                "m1", "t1", sample_event_thread_body(),
                subject="Workshop",
            )
        ])

        assert record.features.has_deadline is True
        assert record.features.has_action is True
        assert record.features.has_registration_link is True

    def test_features_for_plain_message(self):
        record = self.build([make_message("m1", "t1", "Just a friendly note.")])

        assert record.features.has_deadline is False
        assert record.features.has_action is False
        assert record.features.link_count == 0

    def test_recency_hours_recorded(self):
        record = self.build([
            make_message(
                "m1", "t1", "body",
                date_raw="Mon, 12 Jan 2026 09:00:00 +0000",
            )
        ])

        assert record.features.recency_hours == 3.0

    def test_sender_domain_extracted(self):
        record = self.build([
            make_message("m1", "t1", "body", sender="Someone <person@example.org>")
        ])

        assert record.features.sender_domain == "example.org"

    def test_messages_are_retained(self):
        record = self.build([make_message("m1", "t1", "body")])

        assert len(record.messages) == 1
        assert record.messages[0].message_id == "m1"

    def test_html_anchors_are_extracted(self):
        message = make_message("m1", "t1", "Click the link below to register.")

        message.html_bodies = [
            '<a href="https://example.org/register?src=mail">Register now</a>'
        ]

        record = self.build([message])

        urls = [link.url for link in record.links]

        assert any("example.org/register" in url for url in urls)
        assert record.features.has_registration_link is True

    def test_html_anchor_kind_uses_anchor_text(self):
        message = make_message("m1", "t1", "Body text.")

        message.html_bodies = ['<a href="https://example.org/go">Register</a>']

        record = self.build([message])

        assert any(link.kind == "registration" for link in record.links)

    def test_no_importance_conclusion_is_stored(self):
        record = self.build([make_message("m1", "t1", sample_event_thread_body())])

        assert not hasattr(record, "importance")
        assert not hasattr(record.features, "score")
        assert not hasattr(record.features, "is_important")


class TestBuildThreads:

    def test_builds_one_record_per_thread(self):
        messages = [
            make_message("m1", "t1", "a"),
            make_message("m2", "t2", "b"),
            make_message("m3", "t1", "c"),
        ]

        records = threading.build_threads(messages, now=NOW)

        assert len(records) == 2
        assert records[0].message_count == 2

    def test_empty_input_yields_no_threads(self):
        assert threading.build_threads([], now=NOW) == []


class TestSenderDomain:

    def test_extracts_domain(self):
        assert threading.sender_domain("A B <x@example.org>") == "example.org"

    def test_no_address(self):
        assert threading.sender_domain("No Address Here") == ""

    def test_empty(self):
        assert threading.sender_domain("") == ""


class TestMessagesFromRaw:

    def test_converts_raw_gmail_dicts(self):
        raw = make_raw_message(
            "raw-1",
            "thread-1",
            make_text_payload("Raw synthetic body."),
        )

        records = threading.messages_from_raw([raw])

        assert len(records) == 1
        assert records[0].message_id == "raw-1"
        assert records[0].thread_id == "thread-1"
        assert "Raw synthetic body." in records[0].body

    def test_converts_quoted_body(self):
        body = "Fresh reply.\nOn Mon, 12 Jan 2026 someone wrote:\n> old stuff"

        raw = make_raw_message("raw-1", "thread-1", make_text_payload(body))

        records = threading.messages_from_raw([raw])

        assert "Fresh reply." in records[0].body
        assert "old stuff" not in records[0].body
