"""Pipeline orchestration for June Mail.

Wires the deterministic stages together:

    Gmail -> fetch -> clean -> group by thread -> enrich -> serialize

No scoring or AI here. The pipeline produces facts; interpretation is a
later milestone.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import threading
from . import fetch_mail

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
DEFAULT_OUTPUT = os.path.join(DATA_DIR, "processed_emails.json")

SCHEMA_VERSION = "0.2"


@dataclass
class PipelineResult:
    """Everything a caller needs without re-reading the output file."""

    threads: list = field(default_factory=list)
    message_count: int = 0
    deadline_count: int = 0
    action_count: int = 0
    link_count: int = 0
    attachment_count: int = 0
    category_counts: dict = field(default_factory=dict)
    generated_at: str = ""
    output_path: str = ""

    @property
    def thread_count(self) -> int:
        return len(self.threads)


def category_histogram(threads):
    """Count threads per category, including 'general'."""
    counts = {}

    for thread in threads:
        counts[thread.category] = counts.get(thread.category, 0) + 1

    return dict(sorted(counts.items()))


def run_pipeline(max_results=10, label_ids=("INBOX",), service=None, now=None, sync_state=None):
    """
    Fetch, group and enrich recent messages.

    Returns (threads, PipelineResult). The result carries counts only, so
    logging never needs to touch real email bodies.

    Pass a SyncState instance to enable incremental fetch: only messages
    newer than the state's stored timestamp are requested from Gmail, and
    the state is updated in place with the ids processed this run.
    """
    if now is None:
        now = datetime.now(timezone.utc)

    after_timestamp_ms = None

    if sync_state is not None:
        after_timestamp_ms = max(
            (sync_state.last_timestamp_ms(label) for label in label_ids),
            default=0,
        ) or None

    raw_messages = fetch_mail.fetch_messages(
        max_results=max_results,
        label_ids=label_ids,
        service=service,
        after_timestamp_ms=after_timestamp_ms,
    )

    # Defensive filter: the Gmail after: query is approximate, so drop any
    # message the state already knows about.
    if sync_state is not None:
        raw_messages = [
            msg for msg in raw_messages
            if not all(
                sync_state.is_processed(label, msg.get("id", ""))
                for label in label_ids
            )
        ]

    messages = threading.messages_from_raw(raw_messages)
    threads = threading.build_threads(messages, now=now)

    if sync_state is not None:
        for message in messages:
            try:
                timestamp_ms = int(message.internal_date)
            except (TypeError, ValueError):
                timestamp_ms = 0

            for label in label_ids:
                sync_state.mark_processed(label, message.message_id, timestamp_ms)

    deadline_count = sum(thread.features.deadline_count for thread in threads)

    result = PipelineResult(
        threads=threads,
        message_count=len(messages),
        deadline_count=deadline_count,
        action_count=sum(t.features.action_count for t in threads),
        link_count=sum(t.features.link_count for t in threads),
        attachment_count=sum(t.features.attachment_count for t in threads),
        category_counts=category_histogram(threads),
        generated_at=now.isoformat(),
    )

    return threads, result


def build_document(threads, generated_at=None, max_results=None):
    """Build the JSON-ready document for a set of threads."""
    if generated_at is None:
        generated_at = datetime.now(timezone.utc).isoformat()

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "message_limit": max_results,
        "thread_count": len(threads),
        "threads": [thread.to_dict() for thread in threads],
    }


def write_output(threads, output_path=DEFAULT_OUTPUT, generated_at=None, max_results=None):
    """
    Write processed threads to JSON.

    The file lands under data/ which is git-ignored, so real mailbox
    contents are never committed.
    """
    directory = os.path.dirname(output_path)

    if directory:
        os.makedirs(directory, exist_ok=True)

    document = build_document(
        threads,
        generated_at=generated_at,
        max_results=max_results,
    )

    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2, ensure_ascii=False)

    return output_path


def summarize(result):
    """Concise, body-free summary lines for terminal output."""
    lines = [
        f"Processed {result.message_count} messages",
        f"Grouped into {result.thread_count} threads",
        f"Extracted {result.thread_count} structured records",
        f"Deadlines found: {result.deadline_count}",
        f"Actions found: {result.action_count}",
        f"Links found: {result.link_count}",
    ]

    if result.attachment_count:
        lines.append(f"Attachments detected: {result.attachment_count}")

    if result.category_counts:
        breakdown = ", ".join(
            f"{name}={count}" for name, count in result.category_counts.items()
        )
        lines.append(f"Categories: {breakdown}")

    return lines


def print_thread_overview(threads, limit=10):
    """
    Print a compact per-thread view.

    Deliberately metadata-only: subject and counts, never bodies. Subjects
    are needed to confirm the pipeline read the right mail, and the body
    content stays in the JSON output.
    """
    if not threads:
        print("No threads to summarise.")
        return

    print("\nThread overview (metadata only):")

    for thread in threads[:limit]:
        features = thread.features

        markers = []

        if features.has_deadline:
            markers.append("deadline")

        if features.has_action:
            markers.append("action")

        if features.has_registration_link:
            markers.append("registration-link")

        if features.attachment_count:
            markers.append(f"{features.attachment_count} attachment(s)")

        marker_text = f" [{', '.join(markers)}]" if markers else ""

        sender = thread.latest_sender.split("<")[-1].strip("> ") if thread.latest_sender else "unknown"

        print(
            f"  - {thread.category:<14} msgs={thread.message_count} "
            f"links={features.link_count:<3} {sender}{marker_text}"
        )

        if thread.subject:
            print(f"      subject: {thread.subject[:70]}")

    if len(threads) > limit:
        print(f"  ... and {len(threads) - limit} more thread(s)")
