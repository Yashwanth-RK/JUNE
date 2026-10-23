"""
SQLite index for fast search over processed threads.

Uses FTS5 for full-text search and regular tables for structured queries.
Index lives in data/index.sqlite (git-ignored).
"""

import json
import os
import sqlite3
from datetime import datetime

from .pipeline import BASE_DIR, DATA_DIR

DEFAULT_INDEX_PATH = os.path.join(DATA_DIR, "index.sqlite")

SCHEMA = """
-- Main thread table for structured queries
CREATE TABLE IF NOT EXISTS threads (
    thread_id TEXT PRIMARY KEY,
    subject TEXT,
    body TEXT,
    latest_sender TEXT,
    original_sender TEXT,
    senders TEXT,           -- JSON array
    category TEXT,
    category_confidence REAL,
    message_count INTEGER,
    reply_count INTEGER,
    attachment_count INTEGER,
    latest_date TEXT,
    has_deadline INTEGER,
    has_action INTEGER,
    has_attachment INTEGER,
    has_link INTEGER,
    link_count INTEGER,
    action_count INTEGER,
    deadline_count INTEGER,
    created_at TEXT,
    updated_at TEXT
);

-- FTS5 virtual table for full-text search
CREATE VIRTUAL TABLE IF NOT EXISTS threads_fts USING fts5(
    thread_id UNINDEXED,
    subject,
    body,
    senders,
    category,
    content='threads',
    content_rowid='rowid'
);

-- Triggers to keep FTS in sync
CREATE TRIGGER IF NOT EXISTS threads_ai AFTER INSERT ON threads BEGIN
    INSERT INTO threads_fts(rowid, thread_id, subject, body, senders, category)
    VALUES (new.rowid, new.thread_id, new.subject, new.body, new.senders, new.category);
END;

CREATE TRIGGER IF NOT EXISTS threads_ad AFTER DELETE ON threads BEGIN
    INSERT INTO threads_fts(threads_fts, rowid, thread_id, subject, body, senders, category)
    VALUES ('delete', old.rowid, old.thread_id, old.subject, old.body, old.senders, old.category);
END;

CREATE TRIGGER IF NOT EXISTS threads_au AFTER UPDATE ON threads BEGIN
    INSERT INTO threads_fts(threads_fts, rowid, thread_id, subject, body, senders, category)
    VALUES ('delete', old.rowid, old.thread_id, old.subject, old.body, old.senders, old.category);
    INSERT INTO threads_fts(rowid, thread_id, subject, body, senders, category)
    VALUES (new.rowid, new.thread_id, new.subject, new.body, new.senders, new.category);
END;

-- Indexes for structured queries
CREATE INDEX IF NOT EXISTS idx_threads_category ON threads(category);
CREATE INDEX IF NOT EXISTS idx_threads_has_deadline ON threads(has_deadline);
CREATE INDEX IF NOT EXISTS idx_threads_has_action ON threads(has_action);
CREATE INDEX IF NOT EXISTS idx_threads_has_attachment ON threads(has_attachment);
CREATE INDEX IF NOT EXISTS idx_threads_has_link ON threads(has_link);
CREATE INDEX IF NOT EXISTS idx_threads_latest_date ON threads(latest_date);
"""


def get_connection(path=DEFAULT_INDEX_PATH):
    """Open SQLite connection with WAL mode for better concurrency."""
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)

    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    # WAL mode allows concurrent reads during writes
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")

    # Ensure schema exists
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='threads'")
    if not cursor.fetchone():
        conn.executescript(SCHEMA)

    return conn


def init_db(path=DEFAULT_INDEX_PATH):
    """Create tables and triggers if they don't exist."""
    conn = get_connection(path)
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def thread_to_row(thread):
    """Convert ThreadRecord to a row dict for SQLite."""
    from .models import ThreadRecord
    import json

    # Get dict representation
    if hasattr(thread, 'to_dict'):
        d = thread.to_dict()
    elif isinstance(thread, ThreadRecord):
        d = thread.to_dict()
    else:
        d = thread  # assume dict

    now = datetime.now().isoformat()

    return {
        "thread_id": d.get("thread_id", ""),
        "subject": d.get("subject", ""),
        "body": d.get("body", ""),
        "latest_sender": d.get("latest_sender", ""),
        "original_sender": d.get("original_sender", ""),
        "senders": json.dumps(d.get("senders", [])),
        "category": d.get("category", "general"),
        "category_confidence": d.get("category_confidence", 0.0),
        "message_count": d.get("message_count", 0),
        "reply_count": d.get("reply_count", 0),
        "attachment_count": d.get("attachment_count", 0),
        "latest_date": d.get("latest_date", ""),
        "has_deadline": 1 if d.get("features", {}).get("has_deadline") else 0,
        "has_action": 1 if d.get("features", {}).get("has_action") else 0,
        "has_attachment": 1 if d.get("attachment_count", 0) > 0 else 0,
        "has_link": 1 if d.get("features", {}).get("has_any_link") else 0,
        "link_count": d.get("features", {}).get("link_count", 0),
        "action_count": d.get("features", {}).get("action_count", 0),
        "deadline_count": d.get("features", {}).get("deadline_count", 0),
        "created_at": now,
        "updated_at": now,
    }


def upsert_threads(threads, path=DEFAULT_INDEX_PATH):
    """Insert or update multiple threads in the index."""
    conn = get_connection(path)
    init_db(path)  # ensures schema exists

    rows = [thread_to_row(t) for t in threads]

    conn.executemany("""
        INSERT INTO threads (
            thread_id, subject, body, latest_sender, original_sender,
            senders, category, category_confidence, message_count,
            reply_count, attachment_count, latest_date,
            has_deadline, has_action, has_attachment, has_link,
            link_count, action_count, deadline_count,
            created_at, updated_at
        ) VALUES (
            :thread_id, :subject, :body, :latest_sender, :original_sender,
            :senders, :category, :category_confidence, :message_count,
            :reply_count, :attachment_count, :latest_date,
            :has_deadline, :has_action, :has_attachment, :has_link,
            :link_count, :action_count, :deadline_count,
            :created_at, :updated_at
        )
        ON CONFLICT(thread_id) DO UPDATE SET
            subject=excluded.subject,
            body=excluded.body,
            latest_sender=excluded.latest_sender,
            original_sender=excluded.original_sender,
            senders=excluded.senders,
            category=excluded.category,
            category_confidence=excluded.category_confidence,
            message_count=excluded.message_count,
            reply_count=excluded.reply_count,
            attachment_count=excluded.attachment_count,
            latest_date=excluded.latest_date,
            has_deadline=excluded.has_deadline,
            has_action=excluded.has_action,
            has_attachment=excluded.has_attachment,
            has_link=excluded.has_link,
            link_count=excluded.link_count,
            action_count=excluded.action_count,
            deadline_count=excluded.deadline_count,
            updated_at=excluded.updated_at
    """, rows)

    conn.commit()
    conn.close()
    return len(rows)


def delete_threads(thread_ids, path=DEFAULT_INDEX_PATH):
    """Delete threads from the index."""
    if not thread_ids:
        return 0

    conn = get_connection(path)
    placeholders = ','.join('?' for _ in thread_ids)
    cursor = conn.execute(f"DELETE FROM threads WHERE thread_id IN ({placeholders})", thread_ids)
    conn.commit()
    deleted = cursor.rowcount
    conn.close()
    return deleted


def search_threads(query, path=DEFAULT_INDEX_PATH, limit=50, category=None,
                   has_deadline=None, has_action=None, has_attachment=None,
                   has_link=None):
    """
    Full-text search with optional structured filters.

    Returns list of thread dicts matching the query.
    """
    conn = get_connection(path)

    # Handle empty query - return all without FTS
    if not query or not query.strip():
        where = ["1=1"]
        params = []
    else:
        # Escape FTS5 special characters by wrapping in quotes
        # FTS5 treats hyphens as NOT, so quote the whole query as a phrase
        escaped_query = '"' + query.replace('"', '""') + '"'
        where = ["threads_fts MATCH ?"]
        params = [escaped_query]

    if category:
        where.append("threads.category = ?")
        params.append(category)

    if has_deadline is not None:
        where.append("threads.has_deadline = ?")
        params.append(1 if has_deadline else 0)

    if has_action is not None:
        where.append("threads.has_action = ?")
        params.append(1 if has_action else 0)

    if has_attachment is not None:
        where.append("threads.has_attachment = ?")
        params.append(1 if has_attachment else 0)

    if has_link is not None:
        where.append("threads.has_link = ?")
        params.append(1 if has_link else 0)

    where_clause = " AND ".join(where)

    sql = f"""
        SELECT threads.* FROM threads
        JOIN threads_fts ON threads.rowid = threads_fts.rowid
        WHERE {where_clause}
        ORDER BY rank
        LIMIT ?
    """
    params.append(limit)

    cursor = conn.execute(sql, params)
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()

    # Parse JSON fields
    for row in rows:
        if row.get("senders"):
            try:
                row["senders"] = json.loads(row["senders"])
            except json.JSONDecodeError:
                row["senders"] = []

    return rows


def get_thread(thread_id, path=DEFAULT_INDEX_PATH):
    """Get a single thread by ID."""
    conn = get_connection(path)
    cursor = conn.execute("SELECT * FROM threads WHERE thread_id = ?", (thread_id,))
    row = cursor.fetchone()
    conn.close()

    if row:
        row = dict(row)
        if row.get("senders"):
            try:
                row["senders"] = json.loads(row["senders"])
            except json.JSONDecodeError:
                row["senders"] = []
    return row


def count_threads(path=DEFAULT_INDEX_PATH):
    """Return total number of indexed threads."""
    conn = get_connection(path)
    cursor = conn.execute("SELECT COUNT(*) FROM threads")
    count = cursor.fetchone()[0]
    conn.close()
    return count


def rebuild_from_json(json_path, index_path=DEFAULT_INDEX_PATH):
    """
    Rebuild the entire index from a JSON output file.

    Returns number of threads indexed.
    """
    if not os.path.exists(json_path):
        raise FileNotFoundError("JSON output not found: {0}".format(json_path))

    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    threads = data.get('threads', [])

    # Ensure schema exists first
    init_db(index_path)

    # Clear and rebuild
    conn = get_connection(index_path)
    conn.execute("DELETE FROM threads")
    conn.commit()
    conn.close()

    return upsert_threads(threads, index_path)


def get_stats(path=DEFAULT_INDEX_PATH):
    """Get index statistics."""
    conn = get_connection(path)
    stats = {}

    cursor = conn.execute("SELECT COUNT(*) FROM threads")
    stats["total_threads"] = cursor.fetchone()[0]

    cursor = conn.execute("SELECT category, COUNT(*) FROM threads GROUP BY category")
    stats["by_category"] = dict(cursor.fetchall())

    cursor = conn.execute("SELECT COUNT(*) FROM threads WHERE has_deadline = 1")
    stats["with_deadline"] = cursor.fetchone()[0]

    cursor = conn.execute("SELECT COUNT(*) FROM threads WHERE has_action = 1")
    stats["with_action"] = cursor.fetchone()[0]

    cursor = conn.execute("SELECT COUNT(*) FROM threads WHERE has_attachment = 1")
    stats["with_attachment"] = cursor.fetchone()[0]

    cursor = conn.execute("SELECT COUNT(*) FROM threads WHERE has_link = 1")
    stats["with_link"] = cursor.fetchone()[0]

    # Database size
    import os
    stats["db_size_bytes"] = os.path.getsize(path) if os.path.exists(path) else 0

    conn.close()
    return stats