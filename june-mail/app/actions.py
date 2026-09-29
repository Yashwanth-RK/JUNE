"""Deterministic action detection for June Mail.

Simple keyword matching over an imperative verb list. The goal is to
notice that an email asks the reader to *do* something, not to interpret
what they should do about it.
"""

import re

from .models import ActionSignal

ACTION_VERBS = {
    "register": ("register", "registration"),
    "apply": ("apply", "application"),
    "submit": ("submit", "submission"),
    "attend": ("attend", "attendance", "attending"),
    "complete": ("complete", "fill in", "fill out"),
    "form": ("fill the form", "form"),
    "reply": ("reply", "respond"),
    "confirm": ("confirm",),
    "upload": ("upload",),
    "download": ("download",),
    "join": ("join",),
    "report": ("report",),
    "enroll": ("enroll", "enrollment"),
    "rsvp": ("rsvp",),
    "sign_up": ("sign up", "signup", "sign-up"),
    "pay": ("pay", "payment"),
    "renew": ("renew", "renewal"),
    "claim": ("claim",),
    "verify": ("verify", "verification"),
    "review": ("review"),
    "schedule": ("schedule", "reschedule"),
    "invite": ("invited",),
    "nominate": ("nominate", "nomination"),
    "vote": ("vote", "voting"),
}

_PATTERNS = {
    verb: re.compile(r"\b(" + "|".join(re.escape(p) for p in phrases) + r")\b", re.IGNORECASE)
    for verb, phrases in ACTION_VERBS.items()
}

_CONTEXT_WIDTH = 50


def _context(text, start, end, width=_CONTEXT_WIDTH):
    left = max(0, start - width)
    right = min(len(text), end + width // 2)
    return text[left:right].strip()


def extract_actions(text):
    """Find actionable verbs in a body.

    One signal per distinct verb per occurrence window. Returned in
    first-appearance order so output is stable.
    """
    if not text:
        return []

    signals = []
    seen = set()

    for verb, pattern in _PATTERNS.items():
        for match in pattern.finditer(text):
            start, end = match.span()

            key = (verb, start // 80)

            if key in seen:
                continue

            seen.add(key)

            signals.append(
                ActionSignal(
                    verb=verb,
                    phrase=match.group(0),
                    context=_context(text, start, end),
                )
            )

    signals.sort(key=lambda signal: signal.context)

    return signals


def action_verbs(text):
    """Convenience helper returning just the distinct verbs found."""
    return sorted({signal.verb for signal in extract_actions(text)})
