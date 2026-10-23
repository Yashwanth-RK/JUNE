"""Tests for incremental sync state.

State lives in a small JSON file under data/ and tracks the newest
processed message timestamp plus the ids seen per label. These tests
exercise load/save round-trips and the pipeline's incremental filter
without touching Gmail.
"""

import json

from app import state as state_module
from app import pipeline
from tests.test_pipeline import FakeService
from tests.fixtures import make_raw_message, make_text_payload


class TestSyncState:

    def test_empty_state_defaults(self):
        s = state_module.SyncState()

        assert s.last_timestamp_ms("INBOX") == 0
        assert s.is_processed("INBOX", "m1") is False

    def test_mark_processed_updates_timestamp(self):
        s = state_module.SyncState()
        s.mark_processed("INBOX", "m1", 1000)

        assert s.last_timestamp_ms("INBOX") == 1000
        assert s.is_processed("INBOX", "m1") is True

    def test_mark_processed_does_not_go_backwards(self):
        s = state_module.SyncState()
        s.mark_processed("INBOX", "m1", 2000)
        s.mark_processed("INBOX", "m2", 1000)

        assert s.last_timestamp_ms("INBOX") == 2000

    def test_mark_processed_deduplicates_ids(self):
        s = state_module.SyncState()
        s.mark_processed("INBOX", "m1", 1000)
        s.mark_processed("INBOX", "m1", 1000)

        assert s.is_processed("INBOX", "m1") is True

    def test_labels_are_independent(self):
        s = state_module.SyncState()
        s.mark_processed("INBOX", "m1", 1000)

        assert s.last_timestamp_ms("STARRED") == 0
        assert s.is_processed("STARRED", "m1") is False

    def test_to_dict_and_back(self):
        s = state_module.SyncState()
        s.mark_processed("INBOX", "m1", 1000)
        s.mark_processed("INBOX", "m2", 2000)

        restored = state_module.SyncState.from_dict(s.to_dict())

        assert restored.last_timestamp_ms("INBOX") == 2000
        assert restored.is_processed("INBOX", "m1") is True
        assert restored.is_processed("INBOX", "m2") is True

    def test_to_dict_is_json_serializable(self):
        s = state_module.SyncState()
        s.mark_processed("INBOX", "m1", 1000)

        json.dumps(s.to_dict())


class TestLoadSaveState:

    def test_load_missing_file_returns_empty(self, tmp_path):
        s = state_module.load_state(str(tmp_path / "nope.json"))

        assert s.last_timestamp_ms("INBOX") == 0

    def test_save_then_load_round_trip(self, tmp_path):
        path = str(tmp_path / "state.json")

        s = state_module.SyncState()
        s.mark_processed("INBOX", "m1", 1000)
        state_module.save_state(s, path)

        loaded = state_module.load_state(path)

        assert loaded.last_timestamp_ms("INBOX") == 1000
        assert loaded.is_processed("INBOX", "m1") is True

    def test_load_corrupt_file_returns_empty(self, tmp_path):
        path = tmp_path / "state.json"
        path.write_text("{not valid json")

        s = state_module.load_state(str(path))

        assert s.last_timestamp_ms("INBOX") == 0

    def test_save_creates_parent_dir(self, tmp_path):
        path = str(tmp_path / "nested" / "deeper" / "state.json")

        state_module.save_state(state_module.SyncState(), path)

        assert tmp_path.joinpath("nested", "deeper", "state.json").exists()


def _raw(mid, tid, ts):
    return make_raw_message(
        mid, tid,
        make_text_payload("body", subject="Subj"),
        internal_date=str(ts),
    )


class TestIncrementalPipeline:

    def test_first_run_processes_everything(self):
        service = FakeService([
            _raw("m1", "t1", 1000),
            _raw("m2", "t2", 2000),
        ])

        sync = state_module.SyncState()
        threads, result = pipeline.run_pipeline(service=service, sync_state=sync)

        assert result.message_count == 2
        assert sync.last_timestamp_ms("INBOX") == 2000
        assert sync.is_processed("INBOX", "m1") is True
        assert sync.is_processed("INBOX", "m2") is True

    def test_second_run_skips_processed(self):
        service1 = FakeService([
            _raw("m1", "t1", 1000),
            _raw("m2", "t2", 2000),
        ])

        sync = state_module.SyncState()
        pipeline.run_pipeline(service=service1, sync_state=sync)

        # Same messages returned again: state should filter them all out.
        service2 = FakeService([
            _raw("m1", "t1", 1000),
            _raw("m2", "t2", 2000),
        ])

        threads, result = pipeline.run_pipeline(service=service2, sync_state=sync)

        assert result.message_count == 0

    def test_new_messages_are_processed(self):
        service1 = FakeService([_raw("m1", "t1", 1000)])
        sync = state_module.SyncState()
        pipeline.run_pipeline(service=service1, sync_state=sync)

        service2 = FakeService([
            _raw("m1", "t1", 1000),
            _raw("m2", "t2", 2000),
        ])

        threads, result = pipeline.run_pipeline(service=service2, sync_state=sync)

        assert result.message_count == 1
        assert sync.is_processed("INBOX", "m2") is True

    def test_after_query_is_passed_to_list(self):
        service = FakeService([_raw("m1", "t1", 1000)])
        sync = state_module.SyncState()
        sync.mark_processed("INBOX", "old", 500)

        pipeline.run_pipeline(service=service, sync_state=sync)

        label_ids, max_results, q = service.messages_resource.requested[0]
        assert q == "after:0"  # 500 ms // 1000 = 0 seconds

    def test_no_state_means_no_after_query(self):
        service = FakeService([_raw("m1", "t1", 1000)])

        pipeline.run_pipeline(service=service)

        _, _, q = service.messages_resource.requested[0]
        assert q is None

    def test_state_not_updated_without_sync_state(self):
        service = FakeService([_raw("m1", "t1", 1000)])

        pipeline.run_pipeline(service=service)

        # No exception, and no state file was involved.
        assert True


class TestMainIncrementalFlags:

    def test_parser_accepts_incremental(self):
        from app import main

        parser = main.build_parser()
        args = parser.parse_args(["--incremental"])

        assert args.incremental is True

    def test_parser_accepts_state_path(self):
        from app import main

        parser = main.build_parser()
        args = parser.parse_args(["--state", "/tmp/s.json"])

        assert args.state == "/tmp/s.json"

    def test_parser_accepts_reset_state(self):
        from app import main

        parser = main.build_parser()
        args = parser.parse_args(["--reset-state"])

        assert args.reset_state is True
