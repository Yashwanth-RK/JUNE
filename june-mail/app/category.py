"""Deterministic email categorization for June Mail.

Keyword scoring only. This is not a classifier and does not pretend to be
one: when no category scores above the threshold the result is "general"
with confidence 0.0, which downstream ranking can treat as unknown.
"""

import re

GENERAL = "general"

# category -> weighted keyword hits.
# Weight 2.0 means the term is strong evidence for the category,
# 1.0 means it is merely suggestive.
CATEGORY_KEYWORDS = {
    "hackathon": {
        "hackathon": 3.0,
        "hack-a-thon": 3.0,
        "24 hour hack": 2.5,
        "codefest": 2.5,
        "ideathon": 2.5,
        "jamathon": 2.5,
        "buildathon": 2.5,
        "team up to build": 1.5,
    },
    "academic": {
        "assignment": 2.0,
        "homework": 2.0,
        "exam": 2.0,
        "exam schedule": 2.5,
        "timetable": 2.5,
        "semester": 1.5,
        "course": 1.5,
        "internal assessment": 2.0,
        "grading": 1.5,
        "academic": 2.0,
        "syllabus": 1.5,
        "lms": 1.0,
        "cgpa": 2.0,
        "attendance shortage": 2.0,
        "backlog": 1.5,
    },
    "event": {
        "webinar": 2.5,
        "workshop": 2.5,
        "conference": 2.5,
        "summit": 2.0,
        "seminar": 2.0,
        "bootcamp": 2.5,
        "orientation program": 2.5,
        "orientation": 2.0,
        "fest": 1.5,
        "exhibition": 2.0,
        "invitation": 1.5,
        "save the date": 2.5,
    },
    "club": {
        "club": 2.5,
        "societ": 2.0,
        "technical committee": 2.5,
        "student chapter": 2.0,
        "committee": 1.2,
        "membership": 1.8,
        "core committee": 2.2,
    },
    "internship": {
        "internship": 3.0,
        "intern": 2.5,
        "internship application": 3.0,
        "summer internship": 3.0,
        "stipend": 2.0,
        "internship drive": 3.0,
        "apply for an internship": 3.0,
    },
    "career": {
        "job opening": 3.0,
        "recruitment": 2.8,
        "hiring": 2.8,
        "campus drive": 2.8,
        "placement": 2.5,
        "job alert": 2.5,
        "full time role": 2.2,
        "work from home": 1.5,
        "full time position": 2.2,
        "resume": 1.5,
        "referral": 1.5,
    },
    "administrative": {
        "circular": 2.5,
        "notice": 1.8,
        "official notice": 2.5,
        "declaration": 2.0,
        "approval": 1.5,
        "policy update": 2.0,
        "fee": 1.8,
        "payment": 1.5,
        "reimbursement": 2.0,
        "documentation": 1.5,
        "verification": 1.5,
        "id card": 2.0,
        "noc": 1.8,
    },
    "attendance": {
        "attendance": 3.0,
        "absent": 2.0,
        "absenteeism": 2.5,
        "present": 1.2,
        "marked absent": 2.5,
        "attendance shortage": 3.0,
        "biometric": 1.8,
    },
    "announcement": {
        "announcement": 2.8,
        "announced": 2.0,
        "sharing with you": 1.5,
        "invited you": 1.8,
        "update": 1.2,
        "important update": 2.2,
        "breaking": 1.5,
        "new": 0.5,
        "fyi": 1.5,
    },
}

DEFAULT_THRESHOLD = 3.0

# category -> [(compiled_pattern, keyword_weight), ...]
_CATEGORY_PATTERNS = {
    category: [
        (
            re.compile(r"(?<!\w)" + re.escape(keyword) + r"(?!\w)", re.IGNORECASE),
            weight,
        )
        for keyword, weight in keywords.items()
    ]
    for category, keywords in CATEGORY_KEYWORDS.items()
}


def classify(subject, body="", sender=""):
    """
    Score a message against every category.

    Returns (category, confidence) where confidence is a 0..1 ratio of
    the winning score to the total score. The subject is weighted more
    heavily than the body because subject lines are a deliberate signal.
    """
    haystacks = (
        (subject or "", 2.0),
        (body or "", 1.0),
        (sender or "", 0.5),
    )

    scores = {category: 0.0 for category in CATEGORY_KEYWORDS}

    for text, field_weight in haystacks:
        if not text:
            continue

        for category, patterns in _CATEGORY_PATTERNS.items():
            score = sum(
                keyword_weight
                for pattern, keyword_weight in patterns
                if pattern.search(text)
            )

            if score:
                scores[category] += score * field_weight

    total = sum(scores.values())

    if total < DEFAULT_THRESHOLD:
        return GENERAL, 0.0

    best = max(scores, key=lambda category: (scores[category], category))

    return best, round(scores[best] / total, 3)


def category_options():
    """Available categories, for docs and future extension."""
    return [GENERAL] + sorted(CATEGORY_KEYWORDS)
