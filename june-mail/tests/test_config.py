"""Tests for TOML config loading."""

import os
import tempfile

from app import config as config_module


class TestLoadConfig:

    def test_missing_file_returns_empty(self):
        cfg = config_module.load_config("/nonexistent/path.toml")

        assert cfg == {}

    def test_empty_file_returns_empty(self, tmp_path):
        p = tmp_path / "empty.toml"
        p.write_text("")

        cfg = config_module.load_config(str(p))

        assert cfg == {}

    def test_valid_toml_parsed(self, tmp_path):
        p = tmp_path / "cfg.toml"
        p.write_text("max_results = 50\nlabels = ['INBOX', 'STARRED']\n")

        cfg = config_module.load_config(str(p))

        assert cfg["max_results"] == 50
        assert cfg["labels"] == ["INBOX", "STARRED"]

    def test_unknown_keys_dropped(self, tmp_path):
        p = tmp_path / "cfg.toml"
        p.write_text("max_results = 5\nnot_a_real_key = 'x'\n")

        cfg = config_module.load_config(str(p))

        assert "max_results" in cfg
        assert "not_a_real_key" not in cfg

    def test_invalid_toml_returns_empty(self, tmp_path):
        p = tmp_path / "cfg.toml"
        p.write_text("this is not [ valid toml")

        cfg = config_module.load_config(str(p))

        assert cfg == {}

    def test_bool_and_string_values(self, tmp_path):
        p = tmp_path / "cfg.toml"
        p.write_text("""
            quiet = true
            output = "custom.json"
            incremental = false
        """)

        cfg = config_module.load_config(str(p))

        assert cfg["quiet"] is True
        assert cfg["output"] == "custom.json"
        assert cfg["incremental"] is False


class TestMergeWithDefaults:

    def test_empty_config_returns_defaults(self):
        merged = config_module.merge_with_defaults({})

        assert merged["max_results"] == 10
        assert merged["labels"] == ("INBOX",)
        assert merged["quiet"] is False

    def test_config_overrides_defaults(self):
        merged = config_module.merge_with_defaults({
            "max_results": 50,
            "quiet": True,
        })

        assert merged["max_results"] == 50
        assert merged["quiet"] is True
        assert merged["labels"] == ("INBOX",)  # unchanged

    def test_labels_list_becomes_tuple(self):
        merged = config_module.merge_with_defaults({
            "labels": ["INBOX", "STARRED"],
        })

        assert merged["labels"] == ("INBOX", "STARRED")


class TestApplyConfigToArgs:

    def test_applies_where_cli_default(self):
        import argparse
        from app import main

        parser = main.build_parser()
        args = parser.parse_args([])  # all defaults

        config = {"max_results": 25, "quiet": True}
        config_module.apply_config_to_args(args, config)

        assert args.max_results == 25
        assert args.quiet is True

    def test_cli_override_wins(self):
        import argparse
        from app import main

        parser = main.build_parser()
        # User explicitly passed -n 7 and -q
        args = parser.parse_args(["-n", "7", "-q"])

        config = {"max_results": 25, "quiet": False}
        config_module.apply_config_to_args(args, config)

        # CLI wins: 7 not 25, True not False
        assert args.max_results == 7
        assert args.quiet is True

    def test_none_values_in_config_ignored(self):
        import argparse
        from app import main

        parser = main.build_parser()
        args = parser.parse_args([])

        config = {"query": "search term", "category": None}
        config_module.apply_config_to_args(args, config)

        assert args.query == "search term"
        assert args.category is None


class TestGetConfig:

    def test_returns_merged_dict(self, tmp_path, monkeypatch):
        p = tmp_path / "cfg.toml"
        p.write_text("max_results = 30\n")

        monkeypatch.setattr(config_module, "CONFIG_PATH", str(p))

        cfg = config_module.get_config()

        assert cfg["max_results"] == 30
        assert cfg["labels"] == ("INBOX",)