"""
Typed structures for June Mail.

Two layers are modelled:

- MessageRecord: one Gmail message after body cleaning.
- ThreadRecord: one logical conversation, built by grouping messages
  that share a Gmail threadId, plus deterministic enrichment.

Everything here is plain dataclasses so records stay easy to extend and
serialize to JSON without pulling in extra dependencies.
"""

from dataclasses import dataclass, field, asdict
from typing import Any


# Extracted signals ---------------------------------------------------


@dataclass
class Link:
    """A URL found in an email, with a coarse usefulness label."""

    url: str
    context: str = ""
    kind: str = "other"
    is_tracking: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DateSignal:
    """
    A date phrase found in an email body.

    raw_text is always preserved. normalized_date is only filled in when
    the phrase is unambiguous, so callers never mistake a fuzzy phrase
    like "this Friday" for an exact date.
    """

    raw_text: str
    kind: str = "other"
    normalized_date: str | None = None
    is_relative: bool = False
    context: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ActionSignal:
    """An actionable verb detected in an email body."""

    verb: str
    phrase: str = ""
    context: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ImportanceFeatures:
    """
    Deterministic signals a future ranking system can consume.

    This is intentionally *not* a score. Nothing here claims a message is
    important; it only records the observable facts that ranking would
    need to look at.
    """

    has_deadline: bool = False
    deadline_count: int = 0
    has_exact_deadline: bool = False
    has_relative_deadline: bool = False
    has_action: bool = False
    action_count: int = 0
    has_registration_link: bool = False
    has_any_link: bool = False
    link_count: int = 0
    has_event: bool = False
    has_attachment: bool = False
    category: str = "general"
    category_confidence: float = 0.0
    sender_domain: str = ""
    sender_count: int = 0
    message_count: int = 0
    reply_count: int = 0
    recency_hours: float | None = None
    attachment_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AIFeatures:
    """
    Optional signals produced by a local LLM (Ollama).

    Kept strictly separate from ImportanceFeatures so deterministic
    fields are never overwritten by model output. When the enricher is
    disabled or unavailable, this stays None.
    """

    sentiment: str = "unknown"        # positive | neutral | negative | unknown
    urgency: str = "unknown"          # high | medium | low | unknown
    summary: str = ""
    topics: list[str] = field(default_factory=list)
    action_required: bool | None = None
    model: str = ""
    enriched_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# Records -------------------------------------------------------------


@dataclass
class MessageRecord:
    """One Gmail message with cleaned headers and body text."""

    message_id: str
    thread_id: str
    sender: str
    subject: str
    date_raw: str = ""
    body: str = ""
    labels: list[str] = field(default_factory=list)
    recipients: list[str] = field(default_factory=list)
    has_attachment: bool = False
    internal_date: str = ""
    # Raw text/html parts, kept because clean_html strips anchors and the
    # href targets would otherwise be lost.
    html_bodies: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ThreadRecord:
    """
    A logical conversation: all messages sharing one Gmail threadId.

    body holds the latest useful message body. messages keeps every
    individual message so nothing is lost for future ranking stages.
    """

    thread_id: str
    subject: str = ""
    message_ids: list[str] = field(default_factory=list)
    senders: list[str] = field(default_factory=list)
    original_sender: str = ""
    latest_sender: str = ""
    dates: list[str] = field(default_factory=list)
    latest_date: str = ""
    body: str = ""
    links: list[Link] = field(default_factory=list)
    attachments_present: bool = False
    attachment_count: int = 0
    labels: list[str] = field(default_factory=list)
    message_count: int = 0
    reply_count: int = 0
    category: str = "general"
    category_confidence: float = 0.0
    actions: list[ActionSignal] = field(default_factory=list)
    dates_found: list[DateSignal] = field(default_factory=list)
    features: ImportanceFeatures = field(default_factory=ImportanceFeatures)
    messages: list[MessageRecord] = field(default_factory=list)
    ai: AIFeatures | None = None

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict. Nested dataclasses are flattened to dicts."""
        return {
            "thread_id": self.thread_id,
            "subject": self.subject,
            "message_ids": list(self.message_ids),
            "message_count": self.message_count,
            "reply_count": self.reply_count,
            "original_sender": self.original_sender,
            "latest_sender": self.latest_sender,
            "senders": list(self.senders),
            "dates": list(self.dates),
            "latest_date": self.latest_date,
            "body": self.body,
            "links": [link.to_dict() for link in self.links],
            "attachments_present": self.attachments_present,
            "attachment_count": self.attachment_count,
            "labels": list(self.labels),
            "category": self.category,
            "category_confidence": self.category_confidence,
            "actions": [action.to_dict() for action in self.actions],
            "dates_found": [date.to_dict() for date in self.dates_found],
            "features": self.features.to_dict(),
            "messages": [message.to_dict() for message in self.messages],
            "ai": self.ai.to_dict() if self.ai else None,
        }
