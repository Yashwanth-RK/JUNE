"""Tests for the static HTML dashboard generator."""

import json
import tempfile
import os

from app import dashboard
from app import pipeline
from tests.test_pipeline import sample_service


def _threads():
    threads, _ = pipeline.run_pipeline(service=sample_service())
    return threads


class TestBuildDashboardHTML:

    def test_generates_valid_html(self):
        threads = _threads()
        html = dashboard.build_dashboard_html(threads)

        assert html.startswith('<!DOCTYPE html>')
        assert '<html' in html
        assert '</html>' in html
        assert 'June Mail Dashboard' in html

    def test_includes_embedded_css(self):
        threads = _threads()
        html = dashboard.build_dashboard_html(threads)

        assert '.thread' in html
        assert '.badge-tag' in html
        assert 'box-shadow' in html

    def test_includes_embedded_js(self):
        threads = _threads()
        html = dashboard.build_dashboard_html(threads)

        assert 'threadData' in html
        assert 'filterThreads' in html
        assert 'toggleThread' in html

    def test_includes_thread_data(self):
        threads = _threads()
        html = dashboard.build_dashboard_html(threads)

        # Thread data should be embedded as JSON
        for t in threads:
            assert t.thread_id in html
            assert t.subject in html

    def test_includes_category_options(self):
        threads = _threads()
        html = dashboard.build_dashboard_html(threads)

        for t in threads:
            assert f'value="{t.category}"' in html

    def test_empty_threads_handled(self):
        html = dashboard.build_dashboard_html([])

        assert '0' in html  # thread_count
        assert 'June Mail Dashboard' in html


class TestWriteDashboard:

    def test_writes_file(self, tmp_path):
        threads = _threads()
        target = tmp_path / "dash.html"

        written = dashboard.write_dashboard(threads, output_path=str(target))

        assert os.path.exists(written)
        assert written == str(target)

    def test_written_file_is_valid_html(self, tmp_path):
        threads = _threads()
        target = tmp_path / "dash.html"

        dashboard.write_dashboard(threads, output_path=str(target))

        with open(target, 'r', encoding='utf-8') as f:
            html = f.read()

        assert html.startswith('<!DOCTYPE html>')
        assert '</html>' in html

    def test_creates_parent_directory(self, tmp_path):
        threads = _threads()
        target = tmp_path / "nested" / "deep" / "dash.html"

        dashboard.write_dashboard(threads, output_path=str(target))

        assert target.exists()


class TestDictThreadCompatibility:

    def test_build_dashboard_works_with_plain_dicts(self):
        """Dashboard should work with plain dicts (like from JSON load)."""
        threads = _threads()
        # Convert to plain dicts like JSON would produce
        dict_threads = [t.to_dict() for t in threads]

        class DictThread:
            def __init__(self, d):
                self.__dict__.update(d)
            def to_dict(self):
                return self.__dict__

        wrapped = [DictThread(d) for d in dict_threads]
        html = dashboard.build_dashboard_html(wrapped)

        for t in threads:
            assert t.thread_id in html


class TestGenerateFromFile:

    def test_loads_from_json_and_writes_html(self, tmp_path):
        threads, result = pipeline.run_pipeline(service=sample_service())

        # Write the JSON first
        json_path = tmp_path / "emails.json"
        pipeline.write_output(threads, output_path=str(json_path),
                              generated_at=result.generated_at)

        # Generate dashboard from it
        html_path = tmp_path / "dash.html"
        dashboard.generate_from_file(str(json_path), str(html_path))

        assert html_path.exists()
        with open(html_path, 'r', encoding='utf-8') as f:
            html = f.read()

        assert 'June Mail Dashboard' in html
        for t in threads:
            assert t.thread_id in html

    def test_missing_json_raises(self, tmp_path):
        json_path = tmp_path / "nonexistent.json"
        html_path = tmp_path / "dash.html"

        try:
            dashboard.generate_from_file(str(json_path), str(html_path))
            assert False, "should have raised"
        except FileNotFoundError:
            pass


class TestDashboardCLIFlag:

    def test_parser_accepts_dashboard(self):
        from app import main

        args = main.build_parser().parse_args(["--dashboard", "out.html"])
        assert args.dashboard == "out.html"

    def test_dashboard_default_path(self):
        from app import main

        args = main.build_parser().parse_args([])
        assert args.dashboard.endswith("dashboard.html")

    def test_main_generates_dashboard(self, monkeypatch, tmp_path, capsys):
        from app import main

        threads, result = pipeline.run_pipeline(service=sample_service())
        monkeypatch.setattr(pipeline, "run_pipeline", lambda **kwargs: (threads, result))

        html_path = tmp_path / "dash.html"
        exit_code = main.main(["--dashboard", str(html_path), "--no-write", "-q"])

        assert exit_code == 0
        assert html_path.exists()
        assert "Dashboard:" in capsys.readouterr().out

    def test_dashboard_skipped_when_no_threads(self, monkeypatch, capsys):
        from app import main

        monkeypatch.setattr(pipeline, "run_pipeline", lambda **kwargs: ([], pipeline.PipelineResult()))

        exit_code = main.main(["--dashboard", "out.html", "--no-write", "-q"])

        assert exit_code == 0
        assert "Dashboard:" not in capsys.readouterr().out