import base64
from email.utils import getaddresses

from bs4 import BeautifulSoup
from googleapiclient.discovery import build

from .gmail_auth import authenticate


def get_header(headers, name):
    for header in headers:
        if header["name"].lower() == name.lower():
            return header["value"]

    return ""


def decode_body(data):
    decoded = base64.urlsafe_b64decode(data + "===")
    return decoded.decode("utf-8", errors="replace")


def collect_raw_html(payload, found=None):
    """
    Gather raw text/html parts from a MIME payload.

    Link extraction needs the original HTML because clean_html flattens
    anchors down to their text and the href would be lost.
    """
    if found is None:
        found = []

    if payload.get("mimeType") == "text/html":
        data = payload.get("body", {}).get("data")

        if data:
            try:
                found.append(decode_body(data))
            except Exception:
                pass

    for part in payload.get("parts", []):
        collect_raw_html(part, found)

    return found


def clean_html(html):
    soup = BeautifulSoup(html, "html.parser")

    for element in soup(["script", "style", "head"]):
        element.decompose()

    return soup.get_text(
        separator="\n",
        strip=True
    )


def remove_quoted_history(text):
    lines = text.splitlines()
    cleaned = []

    for line in lines:
        stripped = line.strip()

        # Reply history
        if stripped.startswith("On ") and stripped.endswith("wrote:"):
            break

        # Gmail quoted lines
        if stripped.startswith(">"):
            break

        cleaned.append(line)

    return "\n".join(cleaned).strip()


def extract_text(payload):
    """
    Extract the most useful readable text from a Gmail MIME payload.

    Important:
    Forwarded emails can contain nested message/rfc822 parts,
    so we recursively inspect every part instead of stopping
    at the first empty/plain-text part.
    """

    mime_type = payload.get("mimeType", "")

    # ---------------------------------------------------------
    # 1. Direct body
    # ---------------------------------------------------------

    body_data = payload.get("body", {}).get("data")

    if body_data:
        try:
            decoded = decode_body(body_data)

            if mime_type == "text/plain":
                return decoded.strip()

            if mime_type == "text/html":
                return clean_html(decoded)

        except Exception:
            pass

    # ---------------------------------------------------------
    # 2. Recursively inspect MIME parts
    # ---------------------------------------------------------

    candidates = []

    for part in payload.get("parts", []):
        text = extract_text(part)

        if text and text.strip():
            candidates.append(text.strip())

    if not candidates:
        return ""

    # Prefer the longest useful candidate.
    # This is particularly useful for forwarded HTML emails
    # where a short wrapper surrounds a large forwarded message.
    return max(candidates, key=len)


def build_service():
    """Authenticate and return an authorised Gmail API client."""
    creds = authenticate()

    return build(
        "gmail",
        "v1",
        credentials=creds
    )


def list_message_ids(service, max_results=10, label_ids=("INBOX",), after_timestamp_ms=None):
    """
    Return the message ids in a label, newest first.

    When after_timestamp_ms is set, only messages newer than that epoch
    millisecond value are returned, which is how incremental sync avoids
    re-fetching old mail.
    """
    params = {
        "userId": "me",
        "labelIds": list(label_ids),
        "maxResults": max_results,
    }

    if after_timestamp_ms:
        # Gmail's after: operator takes epoch seconds, so drop the
        # millisecond remainder.
        params["q"] = f"after:{after_timestamp_ms // 1000}"

    results = service.users().messages().list(**params).execute()

    return results.get("messages", [])


def fetch_message(service, message_id):
    """Fetch one full message."""
    return service.users().messages().get(
        userId="me",
        id=message_id,
        format="full"
    ).execute()


def fetch_messages(max_results=10, label_ids=("INBOX",), service=None, after_timestamp_ms=None):
    """
    Fetch raw Gmail message dicts for the given labels.

    This is the data entry point for the processing pipeline. It returns
    the untouched Gmail API response so no information is lost before the
    structuring stage.

    Pass after_timestamp_ms to fetch only messages newer than that epoch
    millisecond value (incremental sync).
    """
    if service is None:
        service = build_service()

    message_ids = list_message_ids(
        service, max_results, label_ids, after_timestamp_ms=after_timestamp_ms
    )

    return [
        fetch_message(service, item["id"])
        for item in message_ids
    ]


def to_message_record(msg):
    """Convert a raw Gmail message into a cleaned MessageRecord."""
    from .models import MessageRecord

    payload = msg.get("payload", {})
    headers = payload.get("headers", [])

    body = remove_quoted_history(extract_text(payload))

    return MessageRecord(
        message_id=msg.get("id", ""),
        thread_id=msg.get("threadId", ""),
        sender=get_header(headers, "From"),
        subject=get_header(headers, "Subject"),
        date_raw=get_header(headers, "Date"),
        body=body,
        labels=list(msg.get("labelIds", [])),
        recipients=split_addresses(get_header(headers, "To")),
        has_attachment=has_attachment(payload),
        internal_date=msg.get("internalDate", ""),
        html_bodies=collect_raw_html(payload),
    )


def split_addresses(header_value):
    """
    Parse an address header into a list of readable names.

    Uses email.utils.getaddresses so quoted display names containing
    commas are handled by the standard library instead of hand-rolled
    string splitting.
    """
    if not header_value:
        return []

    addresses = []

    for display_name, address in getaddresses([header_value]):
        value = (display_name or address or "").strip()

        if value:
            addresses.append(value)

    return addresses


def has_attachment(payload):
    """True when any MIME part carries a filename."""
    if not payload:
        return False

    if payload.get("filename"):
        return True

    return any(has_attachment(part) for part in payload.get("parts", []))


def fetch_recent_emails(max_results=10):

    creds = authenticate()

    service = build(
        "gmail",
        "v1",
        credentials=creds
    )

    results = service.users().messages().list(
        userId="me",
        labelIds=["INBOX"],
        maxResults=max_results
    ).execute()

    messages = results.get("messages", [])

    if not messages:
        print("No inbox emails found.")
        return

    print(f"\nFound {len(messages)} inbox emails:\n")

    for message in messages:

        msg = service.users().messages().get(
            userId="me",
            id=message["id"],
            format="full"
        ).execute()

        headers = msg["payload"]["headers"]

        sender = get_header(headers, "From")
        subject = get_header(headers, "Subject")
        date = get_header(headers, "Date")
        thread_id = msg.get("threadId")

        body = extract_text(msg["payload"])

        body = remove_quoted_history(body)

        print("=" * 80)

        print(f"Date:    {date}")
        print(f"From:    {sender}")
        print(f"Subject: {subject}")
        print(f"Thread:  {thread_id}")

        print("\nBODY:")

        if body:
            print(body[:5000])
        else:
            print("[No readable body extracted]")

        print()


if __name__ == "__main__":
    print("June Mail — Recent Inbox Emails")

    fetch_recent_emails(10)
