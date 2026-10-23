"""
Search and filtering over processed ThreadRecords.

Filters operate on in-memory ThreadRecords produced by the pipeline, so
they can be applied before JSON output is written. All matching is
deterministic and case-insensitive where appropriate.
"""


def matches_text(thread, query):
    """True when the query appears in subject, body, or any sender."""
    if not query:
        return True

    needle = query.lower()

    if needle in (thread.subject or "").lower():
        return True

    if needle in (thread.body or "").lower():
        return True

    for sender in thread.senders:
        if needle in sender.lower():
            return True

    for link in thread.links:
        if needle in (link.url or "").lower():
            return True

    return False


def matches_category(thread, category):
    """True when the thread's category equals the requested one."""
    if not category:
        return True

    return thread.category == category


def matches_features(thread, has_deadline=None, has_action=None,
                     has_attachment=None, has_link=None):
    """
    True when the thread satisfies every requested feature flag.

    Passing None for a flag means "do not filter on this feature".
    """
    features = thread.features

    if has_deadline is not None and features.has_deadline != has_deadline:
        return False

    if has_action is not None and features.has_action != has_action:
        return False

    if has_attachment is not None and features.has_attachment != has_attachment:
        return False

    if has_link is not None and features.has_any_link != has_link:
        return False

    return True


def filter_threads(threads, query=None, category=None,
                   has_deadline=None, has_action=None,
                   has_attachment=None, has_link=None):
    """
    Return the subset of threads matching every supplied criterion.

    Criteria are AND-ed together. Passing no criteria returns all threads.
    """
    results = []

    for thread in threads:
        if not matches_text(thread, query):
            continue

        if not matches_category(thread, category):
            continue

        if not matches_features(
            thread,
            has_deadline=has_deadline,
            has_action=has_action,
            has_attachment=has_attachment,
            has_link=has_link,
        ):
            continue

        results.append(thread)

    return results


def has_any_filter(query=None, category=None,
                   has_deadline=None, has_action=None,
                   has_attachment=None, has_link=None):
    """True when at least one filter criterion is active."""
    return any((
        query,
        category,
        has_deadline is not None,
        has_action is not None,
        has_attachment is not None,
        has_link is not None,
    ))
