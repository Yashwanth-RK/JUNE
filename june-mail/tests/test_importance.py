from app.importance import score_importance
from app.models import ImportanceFeatures


def test_empty_features_have_low_score():
    result = score_importance(ImportanceFeatures())
    assert result.score == 0
    assert result.priority == "low"
    assert result.reasons


def test_action_and_recent_message_are_scored():
    features = ImportanceFeatures(has_action=True, action_count=1, recency_hours=2)
    result = score_importance(features)

    assert result.score == 30
    assert result.priority == "low"
    assert any("actionable" in reason.lower() for reason in result.reasons)


def test_registration_event_and_relevant_category_raise_score():
    features = ImportanceFeatures(
        has_registration_link=True,
        has_event=True,
        category="hackathon",
        category_confidence=1.0,
    )
    result = score_importance(features)

    assert result.score == 40
    assert result.priority == "medium"


def test_missing_recency_is_neutral():
    missing = score_importance(ImportanceFeatures(has_action=True))
    explicit_zero = score_importance(
        ImportanceFeatures(has_action=True, recency_hours=0)
    )

    assert missing.score == 15
    assert explicit_zero.score == 30


def test_past_deadline_does_not_get_upcoming_bonus():
    # Current scorer uses only the deadline signal and does not inspect dates.
    # This test captures the current limitation until date-aware scoring is added.
    result = score_importance(
        ImportanceFeatures(has_deadline=True, has_exact_deadline=True)
    )
    assert result.score == 25


def test_score_is_deterministic_and_bounded():
    features = ImportanceFeatures(
        has_deadline=True,
        has_exact_deadline=True,
        has_action=True,
        has_registration_link=True,
        has_event=True,
        category="internship",
        category_confidence=1.0,
        has_attachment=True,
        attachment_count=2,
        recency_hours=1,
    )

    first = score_importance(features)
    second = score_importance(features)

    assert first == second
    assert 0 <= first.score <= 100
    assert first.priority in {"high", "medium", "low"}


def test_past_deadline_test_does_not_claim_date_awareness():
    # ImportanceFeatures does not currently contain a normalized deadline date.
    assert "normalized_deadline_date" not in ImportanceFeatures.__dataclass_fields__
