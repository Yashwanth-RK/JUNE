"""Tests for header, body and HTML cleaning.

All input is synthetic. No Gmail access required.
"""

import pytest

from app import fetch_mail
from tests.fixtures import (
    encode_body,
    make_headers,
    make_html_payload,
    make_multipart_payload,
    make_payload_with_attachment,
    make_text_payload,
)


class TestGetHeader:

    def test_returns_matching_header(self):
        headers = make_headers(Subject="Synthetic subject")

        assert fetch_mail.get_header(headers, "Subject") == "Synthetic subject"

    def test_header_lookup_is_case_insensitive(self):
        headers = make_headers(subject="Mixed Case Subject")

        assert fetch_mail.get_header(headers, "subject") == "Mixed Case Subject"

    def test_missing_header_returns_empty_string(self):
        headers = make_headers()

        assert fetch_mail.get_header(headers, "X-Not-Present") == ""

    def test_empty_header_list(self):
        assert fetch_mail.get_header([], "From") == ""


class TestDecodeBody:

    def test_round_trips_base64(self):
        text = "Hello, synthetic world."

        encoded = encode_body(text)

        assert fetch_mail.decode_body(encoded) == text

    def test_handles_unicode(self):
        text = "Café — naïve"

        assert fetch_mail.decode_body(encode_body(text)) == text


class TestCleanHtml:

    def test_removes_script_and_style_content(self):
        html = (
            "<html><head><style>body{color:red}</style></head>"
            "<body><script>alert('x')</script>"
            "<p>Visible text</p></body></html>"
        )

        cleaned = fetch_mail.clean_html(html)

        assert "Visible text" in cleaned
        assert "alert" not in cleaned
        assert "color:red" not in cleaned

    def test_strips_tags_but_keeps_text(self):
        cleaned = fetch_mail.clean_html("<p>Hello <b>there</b></p>")

        assert "Hello" in cleaned
        assert "there" in cleaned
        assert "<b>" not in cleaned

    def test_empty_html(self):
        assert fetch_mail.clean_html("") == ""


class TestRemoveQuotedHistory:

    def test_removes_gmail_quote_marker(self):
        body = (
            "Here is my answer.\n"
            "\n"
            "On Mon, 12 Jan 2026 someone wrote:\n"
            "> the original message\n"
        )

        cleaned = fetch_mail.remove_quoted_history(body)

        assert "Here is my answer." in cleaned
        assert "wrote:" not in cleaned
        assert "original message" not in cleaned

    def test_removes_quoted_lines(self):
        body = "Reply text.\n> quoted line one\n> quoted line two\n"

        cleaned = fetch_mail.remove_quoted_history(body)

        assert "Reply text." in cleaned
        assert "quoted line" not in cleaned

    def test_keeps_body_without_quotes(self):
        body = "Just a plain body.\nSecond line."

        assert fetch_mail.remove_quoted_history(body) == body


class TestExtractText:

    def test_reads_plain_text_payload(self):
        payload = make_text_payload("Plain synthetic body.")

        assert fetch_mail.extract_text(payload) == "Plain synthetic body."

    def test_reads_html_payload_as_text(self):
        payload = make_html_payload("<p>HTML synthetic body</p>")

        assert "HTML synthetic body" in fetch_mail.extract_text(payload)

    def test_prefers_plain_text_in_multipart(self):
        payload = make_multipart_payload(
            "Plain version wins.",
            "<p>HTML version</p>",
        )

        assert fetch_mail.extract_text(payload) == "Plain version wins."

    def test_reads_nested_multipart(self):
        payload = {
            "mimeType": "multipart/mixed",
            "headers": make_headers(),
            "parts": [
                {
                    "mimeType": "multipart/alternative",
                    "parts": [
                        {
                            "mimeType": "text/plain",
                            "body": {"data": encode_body("Nested plain body.")},
                        },
                    ],
                },
                {
                    "mimeType": "application/pdf",
                    "filename": "a.pdf",
                    "body": {},
                },
            ],
        }

        assert "Nested plain body." in fetch_mail.extract_text(payload)

    def test_empty_payload_returns_empty_string(self):
        assert fetch_mail.extract_text({}) == ""

    def test_prefers_longest_candidate_for_forwarded_mail(self):
        short = "See below."
        long = "Forwarded content. " * 20

        payload = {
            "mimeType": "multipart/alternative",
            "headers": make_headers(),
            "parts": [
                {"mimeType": "text/plain", "body": {"data": encode_body(short)}},
                {"mimeType": "text/plain", "body": {"data": encode_body(long)}},
            ],
        }

        assert fetch_mail.extract_text(payload) == long.strip()


class TestCollectRawHtml:

    def test_collects_html_part(self):
        payload = make_multipart_payload(
            "plain",
            "<a href=\"https://example.org/register\">Register</a>",
        )

        collected = fetch_mail.collect_raw_html(payload)

        assert len(collected) == 1
        assert "example.org/register" in collected[0]

    def test_returns_empty_for_plain_payload(self):
        assert fetch_mail.collect_raw_html(make_text_payload("plain")) == []

    def test_empty_payload(self):
        assert fetch_mail.collect_raw_html({}) == []


class TestHasAttachment:

    def test_detects_attachment(self):
        payload = make_payload_with_attachment("body")

        assert fetch_mail.has_attachment(payload) is True

    def test_no_attachment(self):
        assert fetch_mail.has_attachment(make_text_payload("body")) is False

    def test_empty_payload(self):
        assert fetch_mail.has_attachment({}) is False


class TestSplitAddresses:

    def test_splits_multiple_recipients(self):
        result = fetch_mail.split_addresses(
            '"Alpha One" <a@example.org>, beta@example.org'
        )

        assert result == ["Alpha One", "beta@example.org"]

    def test_empty_header(self):
        assert fetch_mail.split_addresses("") == []

    def test_strips_quotes_and_brackets(self):
        assert fetch_mail.split_addresses('"Name" <x@example.org>') == ["Name"]

    def test_plain_address_without_display_name(self):
        assert fetch_mail.split_addresses("x@example.org") == ["x@example.org"]

    def test_display_name_containing_a_comma(self):
        result = fetch_mail.split_addresses('"Alpha, One" <a@example.org>')

        assert result == ["Alpha, One"]

    def test_mixed_display_names_and_bare_addresses(self):
        result = fetch_mail.split_addresses(
            "Alpha <a@example.org>, beta@example.org, Gamma <g@example.org>"
        )

        assert result == ["Alpha", "beta@example.org", "Gamma"]

    def test_ignores_empty_segments(self):
        assert fetch_mail.split_addresses("a@example.org, , b@example.org") == [
            "a@example.org",
            "b@example.org",
        ]
