"""Tests for the app.main entrypoint.

Runs against a fake service so no Gmail access is needed.
"""

from app import main
from tests.test_pipeline import sample_service


class TestMain:

    def test_returns_zero_on_success(self, monkeypatch, tmp_path):
        from app import pipeline

        threads, result = pipeline.run_pipeline(service=sample_service())

        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        target = tmp_path / "out.json"

        exit_code = main.main(["--no-write", "--output", str(target), "-q"])

        assert exit_code == 0

    def test_no_write_skips_file(self, monkeypatch, tmp_path):
        from app import pipeline

        threads, result = pipeline.run_pipeline(service=sample_service())

        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        target = tmp_path / "should_not_exist.json"

        main.main(["--no-write", "--output", str(target), "-q"])

        assert not target.exists()

    def test_writes_output_file(self, monkeypatch, tmp_path):
        from app import pipeline

        threads, result = pipeline.run_pipeline(service=sample_service())

        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        target = tmp_path / "written.json"

        main.main(["--output", str(target), "-q"])

        assert target.exists()

    def test_prints_summary(self, monkeypatch, capsys):
        from app import pipeline

        threads, result = pipeline.run_pipeline(service=sample_service())

        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        main.main(["--no-write", "-q"])

        captured = capsys.readouterr().out

        assert "Processed 3 messages" in captured
        assert "Grouped into 2 threads" in captured

    def test_does_not_print_bodies(self, monkeypatch, capsys):
        from app import pipeline

        threads, result = pipeline.run_pipeline(service=sample_service())

        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        main.main(["--no-write"])

        captured = capsys.readouterr().out

        assert "Register at" not in captured
        assert "Submit your project" not in captured

    def test_never_prints_credentials(self, monkeypatch, capsys):
        from app import pipeline

        threads, result = pipeline.run_pipeline(service=sample_service())

        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        main.main(["--no-write"])

        captured = capsys.readouterr().out.lower()

        for secret_marker in ("client_secret", "refresh_token", "private_key"):
            assert secret_marker not in captured

    def test_quiet_suppresses_overview(self, monkeypatch, capsys):
        from app import pipeline

        threads, result = pipeline.run_pipeline(service=sample_service())

        monkeypatch.setattr(
            pipeline, "run_pipeline", lambda **kwargs: (threads, result)
        )

        main.main(["--no-write", "-q"])

        assert "Thread overview" not in capsys.readouterr().out

    def test_returns_one_on_failure(self, monkeypatch, capsys):
        from app import pipeline

        def boom(**kwargs):
            raise RuntimeError("synthetic failure")

        monkeypatch.setattr(pipeline, "run_pipeline", boom)

        exit_code = main.main(["--no-write"])

        assert exit_code == 1
        assert "Pipeline failed" in capsys.readouterr().err

    def test_failure_writes_no_output_file(self, monkeypatch, tmp_path):
        from app import pipeline

        def boom(**kwargs):
            raise RuntimeError("synthetic failure")

        monkeypatch.setattr(pipeline, "run_pipeline", boom)

        target = tmp_path / "not_written.json"

        assert main.main(["--output", str(target)]) == 1
        assert not target.exists()


class TestArgumentParser:

    def test_default_max_results(self):
        args = main.build_parser().parse_args([])

        assert args.max_results == 10

    def test_max_results_flag(self):
        args = main.build_parser().parse_args(["-n", "3"])

        assert args.max_results == 3

    def test_label_flag_is_repeatable(self):
        args = main.build_parser().parse_args(["-l", "INBOX", "-l", "STARRED"])

        assert args.labels == ["INBOX", "STARRED"]

    def test_default_output_path_is_under_data(self):
        args = main.build_parser().parse_args([])

        assert args.output.endswith("processed_emails.json")
        assert "data" in args.output

    def test_no_write_flag(self):
        assert main.build_parser().parse_args(["--no-write"]).no_write is True
