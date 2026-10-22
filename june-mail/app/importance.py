"""Deterministic, explainable importance scoring for June Mail."""

from dataclasses import dataclass
from datetime import date
from typing import Any

from app.models import ImportanceFeatures


@dataclass(frozen=True)
class ImportanceScore:
    """Explainable importance score for an email thread."""

    score: int
    priority: str
    reasons: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "priority": self.priority,
            "reasons": list(self.reasons),
        }


# Transparent scoring rules. Related signals are deliberately grouped
# to reduce double-counting.
WEIGHTS = {
    "deadline": 25,
    "action": 15,
    "registration": 15,
    "event": 10,
    "category": 15,
    "attachment": 5,
    "recency": 15,
}

PRIORITY_THRESHOLDS = {
    "high": 70,
    "medium": 35,
}


def score_importance(
    features: ImportanceFeatures,
    *,
    today: date | None = None,
) -> ImportanceScore:
    """Score known email features on a deterministic 0–100 scale.

    Unknown dates and missing recency receive no bonus or penalty.
    Past deadlines never receive an upcoming-deadline bonus.
    """
    score = 0
    reasons: list[str] = []

    # Deadline: count related deadline fields as one signal.
    if features.has_deadline or features.deadline_count > 0:
        if features.has_exact_deadline:
            score += WEIGHTS["deadline"]
            reasons.append("Contains an exact deadline.")
        elif features.has_relative_deadline:
            score += 18
            reasons.append("Mentions a relative deadline that may need confirmation.")
        else:
            score += 10
            reasons.append("Mentions a deadline, but its timing is not fully confirmed.")

    if features.has_action or features.action_count > 0:
        score += WEIGHTS["action"]
        reasons.append("Contains an actionable request or task.")

    if features.has_registration_link:
        score += WEIGHTS["registration"]
        reasons.append("Contains a registration link.")

    if features.has_event:
        score += WEIGHTS["event"]
        reasons.append("Relates to an event or opportunity.")

    category = (features.category or "general").strip().lower()
    confidence = max(0.0, min(1.0, features.category_confidence))
    category_weights = {
        "hackathon": 15,
        "internship": 15,
        "scholarship": 15,
        "opportunity": 12,
        "academic": 10,
        "event": 10,
    }
    category_bonus = category_weights.get(category, 0)
    if category_bonus and confidence >= 0.5:
        score += round(category_bonus * confidence)
        reasons.append(
            f"Category '{category}' is relevant "
            f"(confidence {confidence:.0%})."
        )

    if features.has_attachment or features.attachment_count > 0:
        score += WEIGHTS["attachment"]
        reasons.append("Includes an attachment.")

    # Missing recency is neutral. Very recent messages receive a bonus;
    # older messages gradually receive less, never a negative score.
    if features.recency_hours is not None:
        hours = max(0.0, features.recency_hours)
        if hours <= 6:
            score += 15
            reasons.append("Received within the last 6 hours.")
        elif hours <= 24:
            score += 12
            reasons.append("Received within the last 24 hours.")
        elif hours <= 72:
            score += 7
            reasons.append("Received within the last 3 days.")
        elif hours <= 168:
            score += 3
            reasons.append("Received within the last week.")

    # Clamp the result even if future rules are added.
    score = max(0, min(100, int(score)))

    if score >= PRIORITY_THRESHOLDS["high"]:
        priority = "high"
    elif score >= PRIORITY_THRESHOLDS["medium"]:
        priority = "medium"
    else:
        priority = "low"

    if not reasons:
        reasons.append("No strong importance signals were detected.")

    return ImportanceScore(score=score, priority=priority, reasons=reasons)
