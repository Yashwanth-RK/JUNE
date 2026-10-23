"""Tests for profiling and benchmarking modes."""

import cProfile
import pstats
import tempfile
import os

from app import main
from app import pipeline
from tests.test_pipeline import sample_service


class TestBenchmarkMode:

    def test_parser_accepts_benchmark(self):
        args = main.build_parser().parse_args(["--benchmark", "3"])
        assert args.benchmark == 3

    def test_benchmark_runs_multiple_times(self, monkeypatch, capsys):
        threads, result = pipeline.run_pipeline(service=sample_service())

        call_count = {"n": 0}

        def counting_run_pipeline(**kwargs):
            call_count["n"] += 1
            return threads, result

        monkeypatch.setattr(pipeline, "run_pipeline", counting_run_pipeline)

        exit_code = main.main(["--benchmark", "3", "--no-write", "-q"])

        assert exit_code == 0
        assert call_count["n"] == 3

        output = capsys.readouterr().out
        assert "benchmark (3 runs)" in output
        assert "min:" in output
        assert "mean:" in output
        assert "max:" in output
        assert "stddev:" in output

    def test_benchmark_first_run_prints_full_summary(self, monkeypatch, capsys):
        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(pipeline, "run_pipeline", lambda **kwargs: (threads, result))

        main.main(["--benchmark", "2", "--no-write"])

        output = capsys.readouterr().out
        assert "Processed 3 messages" in output
        assert "Run 2/2:" in output


class TestProfileMode:

    def test_parser_accepts_profile(self):
        args = main.build_parser().parse_args(["--profile", "out.prof"])
        assert args.profile == "out.prof"

    def test_profile_writes_prof_file(self, monkeypatch, tmp_path):
        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(pipeline, "run_pipeline", lambda **kwargs: (threads, result))

        prof_path = tmp_path / "test.prof"
        exit_code = main.main(["--profile", str(prof_path), "--no-write", "-q"])

        assert exit_code == 0
        assert prof_path.exists()
        assert prof_path.stat().st_size > 0

    def test_profile_file_is_valid_cprofile(self, monkeypatch, tmp_path):
        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(pipeline, "run_pipeline", lambda **kwargs: (threads, result))

        prof_path = tmp_path / "test.prof"
        main.main(["--profile", str(prof_path), "--no-write", "-q"])

        # Should be loadable by pstats
        stats = pstats.Stats(str(prof_path))
        assert stats.total_tt > 0

    def test_profile_prints_top_functions(self, monkeypatch, capsys, tmp_path):
        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(pipeline, "run_pipeline", lambda **kwargs: (threads, result))

        prof_path = tmp_path / "test.prof"
        main.main(["--profile", str(prof_path), "--no-write"])

        output = capsys.readouterr().out
        assert "Top 20 functions by cumulative time:" in output

    def test_profile_and_benchmark_mutually_exclusive_behavior(self, monkeypatch, tmp_path, capsys):
        """When both given, benchmark takes precedence (first check in main)."""
        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(pipeline, "run_pipeline", lambda **kwargs: (threads, result))

        prof_path = tmp_path / "test.prof"
        # Both flags: benchmark wins
        main.main(["--benchmark", "2", "--profile", str(prof_path), "--no-write", "-q"])

        output = capsys.readouterr().out
        assert "benchmark (2 runs)" in output
        assert not prof_path.exists()  # Profile not run


class TestRunPipelineOnceHelper:

    def test_runs_full_pipeline(self, monkeypatch):
        from app.main import _run_pipeline_once
        import argparse

        args = argparse.Namespace(
            max_results=10,
            labels=("INBOX",),
            incremental=False,
            reset_state=False,
            query=None,
            category=None,
            deadline=False,
            action=False,
            has_attachment=False,
            has_link=False,
            ai=False,
            ollama_model="llama3.2",
            ollama_host="http://localhost:11434",
            no_write=True,
            output="data/processed_emails.json",
            quiet=False,
        )

        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(pipeline, "run_pipeline", lambda **kwargs: (threads, result))

        out_threads, out_result, filtered, ai = _run_pipeline_once(args, ("INBOX",), None)

        assert out_threads == threads
        assert filtered == 0
        assert ai == 0


class TestPrintSummaryHelper:

    def test_prints_summary(self, capsys):
        from app.main import _print_summary
        import argparse

        threads, result = pipeline.run_pipeline(service=sample_service())
        args = argparse.Namespace(
            ai=False,
            incremental=False,
            quiet=True,
            ollama_model="llama3.2",
        )

        _print_summary(result, 0, 0, args, threads)

        output = capsys.readouterr().out
        assert "Processed 3 messages" in output

    def test_prints_filtered_line(self, capsys):
        from app.main import _print_summary
        import argparse

        threads, result = pipeline.run_pipeline(service=sample_service())
        args = argparse.Namespace(
            ai=False,
            incremental=False,
            quiet=True,
            ollama_model="llama3.2",
        )

        _print_summary(result, 2, 0, args, threads[:1])

        output = capsys.readouterr().out
        assert "Filtered out 2 thread(s); 1 match." in output