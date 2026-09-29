"""Thread grouping and enrichment for June Mail.

A Gmail threadId is the authoritative conversation key, so grouping is a
straight partition on that id. Within a thread, messages are ordered by
their internal timestamp and the newest message supplies the primary
body, while older bodies are kept for context.

Quoted reply history is already stripped per message during cleaning, so
messages are never blindly concatenated here.
"""

from collections import OrderedDict
from datetime import datetime, timezone

from . import actions as action_extractor
from . import category as category_extractor
from . import dates as date_extractor
from . import fetch_mail
from . import links as link_extractor
from .models import ImportanceFeatures, ThreadRecord

MAX_BODY_CHARS = 20000


def sort_key(message):
    """
    Order messages oldest first.

    internalDate is epoch milliseconds and is the most reliable ordering
    key. The parsed Date header is the fallback when it is absent.
    """
    internal = message.internal_date

    if internal:
        try:
            return int(internal)
        except (TypeError, ValueError):
            pass

    parsed = date_extractor.parse_email_date(message.date_raw)

    if parsed:
        return int(parsed.timestamp() * 1000)

    return 0


def group_by_thread(messages):
    """Partition messages into an OrderedDict keyed by Gmail threadId."""
    grouped = OrderedDict()

    for message in messages:
        key = message.thread_id or message.message_id

        grouped.setdefault(key, []).append(message)

    for thread_messages in grouped.values():
        thread_messages.sort(key=sort_key)

    return grouped


def sender_domain(sender):
    """Domain part of a From header, lowercased."""
    if not sender or "@" not in sender:
        return ""

    return sender.rsplit("@", 1)[-1].strip().strip(">").lower()


def _unique(values):
    """Order-preserving de-duplication."""
    seen = set()
    ordered = []

    for value in values:
        if not value or value in seen:
            continue

        seen.add(value)
        ordered.append(value)

    return ordered


def _recency_hours(parsed_date, now):
    """Age of a message in hours, or None when the date is unusable."""
    if parsed_date is None:
        return None

    if parsed_date.tzinfo is None:
        parsed_date = parsed_date.replace(tzinfo=timezone.utc)

    delta = now - parsed_date

    return round(delta.total_seconds() / 3600, 2)


def build_thread_record(thread_id, messages, now=None):
    """
    Turn an ordered list of messages into one enriched ThreadRecord.

    Enrichment is deliberately read-only: it records what was observed
    (links, dates, actions, category) without drawing conclusions.
    """
    if now is None:
        now = datetime.now(timezone.utc)

    ordered = sorted(messages, key=sort_key)
    latest = ordered[-1] if ordered else None
    original = ordered[0] if ordered else None

    subject = _unique([message.subject for message in ordered if message.subject])
    subject_line = subject[0] if subject else ""

    if len(subject) > 1 and subject_line.lower().startswith("re:"):
        # Keep the richest subject variant: some clients mangle replies.
        base = subject_line[3:].strip()
        for candidate in subject[1:]:
            cleaned = candidate[3:].strip() if candidate.lower().startswith("re:") else candidate
            if len(cleaned) > len(base):
                base = cleaned
        subject_line = base

    senders = _unique([message.sender for message in ordered if message.sender])
    dates = [message.date_raw for message in ordered if message.date_raw]

    body = (latest.body if latest else "")[:MAX_BODY_CHARS]

    # Older bodies contribute context only, and are appended in order so
    # earlier replies stay readable without duplicating quote blocks.
    earlier_bodies = [
        message.body.strip()
        for message in ordered[:-1]
        if message.body.strip()
    ]

    if earlier_bodies:
        body = (
            body
            + "\n\n--- earlier in thread ---\n"
            + "\n\n".join(earlier_bodies[:3])
        )[:MAX_BODY_CHARS]

    reference = (
        date_extractor.parse_email_date(latest.date_raw)
        if latest
        else None
    )

    # Anchors are read from the original HTML because the cleaned body text
    # has already had its tags stripped.
    html = "\n".join(
        part for message in ordered for part in message.html_bodies
    )

    links = link_extractor.extract_links(body, html)
    date_signals = date_extractor.extract_date_signals(body, reference)
    action_signals = action_extractor.extract_actions(body)

    category, confidence = category_extractor.classify(
        subject_line,
        body,
        latest.sender if latest else "",
    )

    deadlines = date_extractor.deadline_signals(date_signals)
    exact_deadlines = [d for d in deadlines if d.normalized_date and not d.is_relative]
    relative_deadlines = [d for d in deadlines if d.is_relative]

    useful_links = link_extractor.filter_useful_links(links)
    registration_links = [link for link in useful_links if link.kind == "registration"]

    attachment_count = sum(1 for message in ordered if message.has_attachment)

    features = ImportanceFeatures(
        has_deadline=bool(deadlines),
        deadline_count=len(deadlines),
        has_exact_deadline=bool(exact_deadlines),
        has_relative_deadline=bool(relative_deadlines),
        has_action=bool(action_signals),
        action_count=len(action_signals),
        has_registration_link=bool(registration_links),
        has_any_link=bool(useful_links),
        link_count=len(useful_links),
        has_event=date_extractor.has_event_signal(body),
        has_attachment=attachment_count > 0,
        attachment_count=attachment_count,
        category=category,
        category_confidence=confidence,
        sender_domain=sender_domain(latest.sender if latest else ""),
        sender_count=len(senders),
        message_count=len(ordered),
        reply_count=max(0, len(ordered) - 1),
        recency_hours=_recency_hours(reference, now),
    )

    return ThreadRecord(
        thread_id=thread_id,
        subject=subject_line,
        message_ids=[message.message_id for message in ordered],
        senders=senders,
        original_sender=original.sender if original else "",
        latest_sender=latest.sender if latest else "",
        dates=dates,
        latest_date=latest.date_raw if latest else "",
        body=body,
        links=links,
        attachments_present=attachment_count > 0,
        attachment_count=attachment_count,
        labels=list(latest.labels) if latest else [],
        message_count=len(ordered),
        reply_count=max(0, len(ordered) - 1),
        category=category,
        category_confidence=confidence,
        actions=action_signals,
        dates_found=date_signals,
        features=features,
        messages=ordered,
    )


def build_threads(messages, now=None):
    """Group messages by thread and build a record for each thread."""
    grouped = group_by_thread(messages)

    return [
        build_thread_record(thread_id, thread_messages, now=now)
        for thread_id, thread_messages in grouped.items()
    ]


def messages_from_raw(raw_messages):
    """Convert raw Gmail API dicts into cleaned MessageRecords."""
    return [fetch_mail.to_message_record(msg) for msg in raw_messages]
