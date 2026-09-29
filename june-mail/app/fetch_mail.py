import base64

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
