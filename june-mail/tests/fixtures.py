"""Synthetic fixtures for June Mail tests.

Every fixture here is invented. No real Gmail content, addresses, tokens
or credentials appear anywhere in this file or the tests that use it.
"""

from app.models import MessageRecord


def make_headers(headers=None, **overrides):
    """
    Build a Gmail-style headers list.

    Overrides replace an existing header case-insensitively rather than
    appending a second logical header, so a fixture can never contain
    both "Subject" and "subject".
    """
    values = {
        "From": "Synthetic Sender <sender@example.org>",
        "To": "student@example.edu",
        "Subject": "Synthetic subject",
        "Date": "Mon, 12 Jan 2026 09:00:00 +0000",
    }

    for name, value in overrides.items():
        for existing in values:
            if existing.lower() == name.lower():
                values.pop(existing)
                break

        values[name] = value

    if headers is not None:
        return list(headers)

    return [
        {"name": name, "value": value}
        for name, value in values.items()
    ]


def make_text_payload(body, subject="Synthetic subject"):
    """A minimal text/plain Gmail payload."""
    return {
        "mimeType": "text/plain",
        "body": {"data": encode_body(body)},
        "headers": make_headers(subject=subject),
    }


def make_html_payload(html, subject="Synthetic subject"):
    """A minimal text/html Gmail payload with no plain-text alternative."""
    return {
        "mimeType": "text/html",
        "body": {"data": encode_body(html)},
        "headers": make_headers(subject=subject),
    }


def make_multipart_payload(text, html, subject="Synthetic subject"):
    """A multipart/alternative payload carrying both formats."""
    return {
        "mimeType": "multipart/alternative",
        "headers": make_headers(subject=subject),
        "parts": [
            {
                "mimeType": "text/plain",
                "body": {"data": encode_body(text)},
            },
            {
                "mimeType": "text/html",
                "body": {"data": encode_body(html)},
            },
        ],
    }


def make_payload_with_attachment(text, filename="notice.pdf"):
    """A multipart/mixed payload carrying one attachment."""
    return {
        "mimeType": "multipart/mixed",
        "headers": make_headers(),
        "parts": [
            {
                "mimeType": "text/plain",
                "body": {"data": encode_body(text)},
            },
            {
                "mimeType": "application/pdf",
                "filename": filename,
                "body": {"attachmentId": "synthetic-attachment-1"},
            },
        ],
    }


def make_raw_message(
    message_id,
    thread_id,
    payload,
    labels=("INBOX",),
    internal_date="1768218000000",
):
    """A raw Gmail API message dict."""
    return {
        "id": message_id,
        "threadId": thread_id,
        "internalDate": internal_date,
        "labelIds": list(labels),
        "payload": payload,
    }


def make_message(
    message_id,
    thread_id,
    body="",
    sender="Synthetic Sender <sender@example.org>",
    subject="Synthetic subject",
    date_raw="Mon, 12 Jan 2026 09:00:00 +0000",
    labels=("INBOX",),
    internal_date="1768218000000",
    has_attachment=False,
):
    """A MessageRecord, bypassing Gmail entirely."""
    return MessageRecord(
        message_id=message_id,
        thread_id=thread_id,
        sender=sender,
        subject=subject,
        date_raw=date_raw,
        body=body,
        labels=list(labels),
        recipients=["student@example.edu"],
        has_attachment=has_attachment,
        internal_date=internal_date,
    )


def encode_body(text):
    """Encode text the way the Gmail API does (urlsafe base64)."""
    import base64

    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")


def sample_event_thread_body():
    """A body with a registration link, an action and a clear deadline."""
    return (
        "Synthetic Coding Club announces a one day workshop.\n"
        "Date: 15 March 2026\n"
        "Last date to register is 10 March 2026.\n"
        "Register at https://example.org/register?ref=newsletter\n"
        "Please confirm your attendance.\n"
    )


def sample_hackathon_body():
    """A body that should classify as a hackathon."""
    return (
        "Hackathon 2026 registration is open.\n"
        "Build with your team for 36 hours.\n"
        "Submit your project before 20 March 2026.\n"
        "Apply now at https://example.org/apply\n"
    )
