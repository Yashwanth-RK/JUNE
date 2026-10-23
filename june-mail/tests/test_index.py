"""Tests for the SQLite search index."""

import json
import tempfile
import os

from app import index
from app import pipeline
from tests.test_pipeline import sample_service


def _threads():
    threads, _ = pipeline.run_pipeline(service=sample_service())
    return threads


class TestIndexSchema:

    def test_init_db_creates_tables(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        conn = index.get_connection(str(db_path))
        index.init_db(str(db_path))
        conn.close()

        # Verify tables exist
        conn = index.get_connection(str(db_path))
        cursor = conn.execute("""
            SELECT name FROM sqlite_master WHERE type='table'
        """)
        tables = [row[0] for row in cursor.fetchall()]
        conn.close()

        assert "threads" in tables
        assert "threads_fts" in tables

    def test_wal_mode_enabled(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        conn = index.get_connection(str(db_path))
        cursor = conn.execute("PRAGMA journal_mode")
        mode = cursor.fetchone()[0]
        conn.close()
        assert mode == "wal"


class TestUpsertThreads:

    def test_upsert_inserts_threads(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()

        count = index.upsert_threads(threads, str(db_path))

        assert count == len(threads)

        # Verify data
        conn = index.get_connection(str(db_path))
        cursor = conn.execute("SELECT COUNT(*) FROM threads")
        assert cursor.fetchone()[0] == len(threads)
        conn.close()

    def test_upsert_updates_existing(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()

        index.upsert_threads(threads, str(db_path))

        # Modify and re-upsert
        modified = threads[0].to_dict()
        modified["subject"] = "UPDATED SUBJECT"

        class FakeThread:
            def __init__(self, d):
                self.__dict__.update(d)
            def to_dict(self):
                return self.__dict__

        index.upsert_threads([FakeThread(modified)], str(db_path))

        # Verify update
        conn = index.get_connection(str(db_path))
        cursor = conn.execute("SELECT subject FROM threads WHERE thread_id = ?", (threads[0].thread_id,))
        row = cursor.fetchone()
        conn.close()

        assert row[0] == "UPDATED SUBJECT"

    def test_upsert_returns_count(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()

        count = index.upsert_threads(threads[:1], str(db_path))
        assert count == 1

        count = index.upsert_threads(threads, str(db_path))
        assert count == len(threads)


class TestSearchThreads:

    def test_search_by_text(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        # Search for a word in the subject
        results = index.search_threads("workshop", str(db_path))

        assert len(results) >= 1
        assert any("workshop" in r["subject"].lower() for r in results)

    def test_search_by_category_filter(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        categories = {t.category for t in threads}
        for cat in categories:
            results = index.search_threads("", str(db_path), category=cat)
            assert all(r["category"] == cat for r in results)

    def test_search_by_deadline_filter(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        results = index.search_threads("", str(db_path), has_deadline=True)
        assert all(r["has_deadline"] == 1 for r in results)

        results = index.search_threads("", str(db_path), has_deadline=False)
        assert all(r["has_deadline"] == 0 for r in results)

    def test_search_by_action_filter(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        results = index.search_threads("", str(db_path), has_action=True)
        assert all(r["has_action"] == 1 for r in results)

    def test_search_by_attachment_filter(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        results = index.search_threads("", str(db_path), has_attachment=True)
        assert all(r["has_attachment"] == 1 for r in results)

    def test_search_by_link_filter(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        results = index.search_threads("", str(db_path), has_link=True)
        assert all(r["has_link"] == 1 for r in results)

    def test_search_combined_filters(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        results = index.search_threads(
            "", str(db_path),
            has_deadline=True,
            has_action=True,
        )
        for r in results:
            assert r["has_deadline"] == 1
            assert r["has_action"] == 1

    def test_search_limit(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        results = index.search_threads("", str(db_path), limit=1)
        assert len(results) <= 1

    def test_empty_query_returns_all(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        results = index.search_threads("", str(db_path))
        assert len(results) == len(threads)

    def test_nonexistent_term_returns_empty(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        results = index.search_threads("zzz-nonexistent-zzz", str(db_path))
        assert results == []


class TestGetThread:

    def test_get_existing_thread(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        thread = index.get_thread(threads[0].thread_id, str(db_path))

        assert thread is not None
        assert thread["thread_id"] == threads[0].thread_id

    def test_get_nonexistent_thread(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        thread = index.get_thread("nonexistent", str(db_path))

        assert thread is None


class TestCountThreads:

    def test_count_matches_upserted(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()

        index.upsert_threads(threads, str(db_path))
        count = index.count_threads(str(db_path))

        assert count == len(threads)


class TestDeleteThreads:

    def test_delete_removes_threads(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        deleted = index.delete_threads([threads[0].thread_id], str(db_path))

        assert deleted == 1
        assert index.count_threads(str(db_path)) == len(threads) - 1

    def test_delete_nonexistent(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        deleted = index.delete_threads(["nonexistent"], str(db_path))

        assert deleted == 0


class TestRebuildFromJson:

    def test_rebuild_from_json_file(self, tmp_path):
        threads, result = pipeline.run_pipeline(service=sample_service())
        json_path = tmp_path / "emails.json"
        index_path = tmp_path / "index.sqlite"

        pipeline.write_output(threads, output_path=str(json_path),
                              generated_at=result.generated_at)

        count = index.rebuild_from_json(str(json_path), str(index_path))

        assert count == len(threads)
        assert index.count_threads(str(index_path)) == len(threads)

    def test_rebuild_missing_json_raises(self, tmp_path):
        json_path = tmp_path / "missing.json"
        index_path = tmp_path / "index.sqlite"

        try:
            index.rebuild_from_json(str(json_path), str(index_path))
            assert False, "should have raised"
        except FileNotFoundError:
            pass


class TestGetStats:

    def test_stats_includes_all_fields(self, tmp_path):
        db_path = tmp_path / "test.sqlite"
        threads = _threads()
        index.upsert_threads(threads, str(db_path))

        stats = index.get_stats(str(db_path))

        assert "total_threads" in stats
        assert "by_category" in stats
        assert "with_deadline" in stats
        assert "with_action" in stats
        assert "with_attachment" in stats
        assert "with_link" in stats
        assert "db_size_bytes" in stats
        assert stats["total_threads"] == len(threads)


class TestMainIndexFlags:

    def test_parser_accepts_index(self):
        from app import main

        args = main.build_parser().parse_args(["--index"])
        assert args.index is True

    def test_parser_accepts_index_path(self):
        from app import main

        args = main.build_parser().parse_args(["--index-path", "/tmp/x.sqlite"])
        assert args.index_path == "/tmp/x.sqlite"

    def test_parser_accepts_rebuild_index(self):
        from app import main

        args = main.build_parser().parse_args(["--rebuild-index"])
        assert args.rebuild_index is True

    def test_parser_accepts_index_stats(self):
        from app import main

        args = main.build_parser().parse_args(["--index-stats"])
        assert args.index_stats is True

    def test_main_index_updates_after_run(self, monkeypatch, tmp_path):
        from app import main

        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(pipeline, "run_pipeline", lambda **kwargs: (threads, result))

        idx_path = tmp_path / "test.sqlite"
        exit_code = main.main(["--index", "--index-path", str(idx_path), "--no-write", "-q"])

        assert exit_code == 0
        assert idx_path.exists()
        assert index.count_threads(str(idx_path)) == len(threads)

    def test_main_rebuild_index(self, monkeypatch, tmp_path):
        from app import main

        threads, result = pipeline.run_pipeline(service=sample_service())
        json_path = tmp_path / "emails.json"
        pipeline.write_output(threads, output_path=str(json_path),
                              generated_at=result.generated_at)

        idx_path = tmp_path / "test.sqlite"
        exit_code = main.main(["--rebuild-index", "--index-path", str(idx_path),
                               "--output", str(json_path), "--no-write", "-q"])

        assert exit_code == 0
        assert idx_path.exists()
        assert index.count_threads(str(idx_path)) == len(threads)

    def test_main_index_stats(self, monkeypatch, tmp_path, capsys):
        from app import main

        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(pipeline, "run_pipeline", lambda **kwargs: (threads, result))

        idx_path = tmp_path / "test.sqlite"
        # First create index
        index.upsert_threads(threads, str(idx_path))

        exit_code = main.main(["--index-stats", "--index-path", str(idx_path)])

        assert exit_code == 0
        output = capsys.readouterr().out
        assert "Search Index Statistics:" in output
        assert "Total threads:" in output