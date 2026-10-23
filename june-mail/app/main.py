"""
June Mail entry point.

    cd ~/projects/JUNE/june-mail
    python -m app.main

Runs the deterministic pipeline: fetch, clean, group by thread,
extract metadata, and write JSON output to data/.

With --incremental, only messages newer than the last recorded sync
timestamp are processed. State lives in data/state.json (git-ignored).

Configuration can be set in config.toml (see config.toml.example). CLI
flags always override config file values.

Terminal output is intentionally concise. Email bodies are written to the
JSON file under data/ (git-ignored) and are not dumped to the console.
"""

import argparse
import sys

from . import config as config_module
from . import enrich as enrich_module
from . import pipeline
from . import search
from . import state as state_module


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m app.main",
        description="Run the June Mail email processing pipeline.",
    )

    parser.add_argument(
        "-n", "--max-results",
        type=int,
        default=10,
        help="How many recent messages to process (default: 10).",
    )

    parser.add_argument(
        "-l", "--label",
        action="append",
        dest="labels",
        help="Gmail label to read. Repeatable. Default: INBOX.",
    )

    parser.add_argument(
        "-o", "--output",
        default=pipeline.DEFAULT_OUTPUT,
        help=f"JSON output path (default: {pipeline.DEFAULT_OUTPUT}).",
    )

    parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="Only print the summary, skip the per-thread overview.",
    )

    parser.add_argument(
        "--no-write",
        action="store_true",
        help="Run the pipeline but do not write the JSON file.",
    )

    parser.add_argument(
        "--incremental",
        action="store_true",
        help="Only process messages newer than the last recorded sync.",
    )

    parser.add_argument(
        "--state",
        default=state_module.DEFAULT_STATE_PATH,
        help=f"Path to incremental sync state (default: {state_module.DEFAULT_STATE_PATH}).",
    )

    parser.add_argument(
        "--reset-state",
        action="store_true",
        help="Discard existing sync state before running (forces a full re-fetch).",
    )

    parser.add_argument(
        "-s", "--search",
        dest="query",
        help="Only keep threads whose subject, body, sender or links contain this text.",
    )

    parser.add_argument(
        "-c", "--category",
        help="Only keep threads classified under this category.",
    )

    parser.add_argument(
        "-d", "--deadline",
        action="store_true",
        help="Only keep threads that contain a deadline.",
    )

    parser.add_argument(
        "-a", "--action",
        action="store_true",
        help="Only keep threads that contain an actionable verb.",
    )

    parser.add_argument(
        "--has-attachment",
        action="store_true",
        help="Only keep threads with at least one attachment.",
    )

    parser.add_argument(
        "--has-link",
        action="store_true",
        help="Only keep threads with at least one useful link.",
    )

    parser.add_argument(
        "--ai",
        action="store_true",
        help="Enrich threads with a local Ollama model (optional, offline).",
    )

    parser.add_argument(
        "--ollama-model",
        default=enrich_module.DEFAULT_MODEL,
        help=f"Ollama model name for --ai (default: {enrich_module.DEFAULT_MODEL}).",
    )

    parser.add_argument(
        "--ollama-host",
        default=enrich_module.DEFAULT_HOST,
        help=f"Ollama server URL (default: {enrich_module.DEFAULT_HOST}).",
    )

    parser.add_argument(
        "--config",
        default=config_module.CONFIG_PATH,
        help=f"Path to TOML config file (default: {config_module.CONFIG_PATH}).",
    )

    return parser


def _build_parser_with_config():
    """Create parser, load config, set defaults, return parser."""
    parser = build_parser()

    # First pass: parse just --config to know which file to load.
    # Use parse_known_args so we don't fail on other flags.
    args, _ = parser.parse_known_args()

    # Load and merge config with defaults.
    config = config_module.get_config(args.config)

    # Set parser defaults from config (CLI flags override automatically).
    parser.set_defaults(**config)

    return parser


def main(argv=None):
    parser = _build_parser_with_config()
    args = parser.parse_args(argv)

    labels = tuple(args.labels) if args.labels else ("INBOX",)

    print("June Mail pipeline")

    sync_state = None

    if args.incremental:
        if args.reset_state:
            sync_state = state_module.SyncState()
        else:
            sync_state = state_module.load_state(args.state)

    try:
        threads, result = pipeline.run_pipeline(
            max_results=args.max_results,
            label_ids=labels,
            sync_state=sync_state,
        )
    except Exception as exc:
        print(f"\nPipeline failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.incremental and sync_state is not None:
        state_module.save_state(sync_state, args.state)

    # Apply search/filter before writing so the JSON only holds matches.
    total_before = len(threads)

    threads = search.filter_threads(
        threads,
        query=args.query,
        category=args.category,
        has_deadline=True if args.deadline else None,
        has_action=True if args.action else None,
        has_attachment=True if args.has_attachment else None,
        has_link=True if args.has_link else None,
    )

    filtered_out = total_before - len(threads)

    ai_enriched = 0

    if args.ai and threads:
        enricher = enrich_module.OllamaEnricher(
            host=args.ollama_host,
            model=args.ollama_model,
        )

        try:
            ai_enriched = enricher.enrich_threads(threads)
        except Exception as exc:
            print(
                f"AI enrichment skipped: {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )

    if args.no_write:
        result.output_path = "(not written)"
    else:
        pipeline.write_output(
            threads,
            output_path=args.output,
            generated_at=result.generated_at,
            max_results=args.max_results,
        )
        result.output_path = args.output

    print()
    print("\n".join(pipeline.summarize(result)))

    if filtered_out:
        print(f"Filtered out {filtered_out} thread(s); {len(threads)} match.")

    if args.ai:
        print(f"AI enriched {ai_enriched}/{len(threads)} thread(s) with {args.ollama_model}.")

    if args.incremental:
        print(f"Sync state: {args.state}")

    if not args.quiet:
        pipeline.print_thread_overview(threads)

    print(f"\nJSON output: {result.output_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
