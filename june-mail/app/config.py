"""
TOML configuration for June Mail.

Reads ~/projects/JUNE/june-mail/config.toml (or a custom path) and
exposes a flat dict of CLI-compatible defaults. CLI flags always take
precedence over config file values.
"""

import os

from .pipeline import BASE_DIR, DATA_DIR, DEFAULT_OUTPUT

CONFIG_PATH = os.path.join(BASE_DIR, "config.toml")

# Keys the config file may contain (maps to CLI arg names).
VALID_KEYS = {
    "max_results",
    "labels",
    "output",
    "quiet",
    "no_write",
    "incremental",
    "state",
    "reset_state",
    "query",
    "category",
    "deadline",
    "action",
    "has_attachment",
    "has_link",
    "ai",
    "ollama_model",
    "ollama_host",
}

DEFAULTS = {
    "max_results": 10,
    "labels": ("INBOX",),
    "output": DEFAULT_OUTPUT,
    "quiet": False,
    "no_write": False,
    "incremental": False,
    "state": os.path.join(DATA_DIR, "state.json"),
    "reset_state": False,
    "query": None,
    "category": None,
    "deadline": False,
    "action": False,
    "has_attachment": False,
    "has_link": False,
    "ai": False,
    "ollama_model": None,
    "ollama_host": None,
}


def load_config(path=CONFIG_PATH):
    """
    Load config from TOML file. Returns a dict with DEFAULTS as fallback.

    Unknown keys are ignored. Missing file returns empty dict (all defaults).
    """
    if not os.path.exists(path):
        return {}

    try:
        import tomllib
    except ImportError:
        return {}

    try:
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    except Exception:
        return {}

    # Only keep valid keys; silently drop unknown ones.
    return {k: v for k, v in raw.items() if k in VALID_KEYS}


def merge_with_defaults(config):
    """Overlay config onto DEFAULTS, returning a new dict."""
    merged = DEFAULTS.copy()
    merged.update(config)

    # Ensure labels is a tuple if it's a list from TOML.
    if "labels" in config and isinstance(config["labels"], list):
        merged["labels"] = tuple(config["labels"])

    return merged


def apply_config_to_args(args, config):
    """
    Mutate argparse.Namespace in place: config values become defaults
    only where the user did not explicitly provide that flag.

    We detect "explicit" by checking if the value differs from the
    parser's default. But argparse doesn't expose that easily, so we
    compare against a known baseline of CLI defaults.
    """
    # These are the argparse defaults from build_parser().
    cli_defaults = {
        "max_results": 10,
        "labels": None,  # becomes ("INBOX",) in main()
        "output": DEFAULTS["output"],
        "quiet": False,
        "no_write": False,
        "incremental": False,
        "state": DEFAULTS["state"],
        "reset_state": False,
        "query": None,
        "category": None,
        "deadline": False,
        "action": False,
        "has_attachment": False,
        "has_link": False,
        "ai": False,
        "ollama_model": None,
        "ollama_host": None,
    }

    for key, value in config.items():
        # Only apply if the user didn't override on CLI.
        # (args.value != cli_defaults[key] means they passed it)
        current = getattr(args, key, None)

        if current == cli_defaults.get(key):
            setattr(args, key, value)


# Public helpers for other modules that need config-aware defaults.

def get_config(path=None):
    """Convenience: load, merge, return full dict."""
    if path is None:
        path = CONFIG_PATH
    return merge_with_defaults(load_config(path))