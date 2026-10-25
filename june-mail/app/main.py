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

Profiling: --profile writes a .prof file for cProfile analysis.
Benchmark: --benchmark N runs the pipeline N times and reports timing stats.
API Server: --api starts a FastAPI server for programmatic access.

Terminal output is intentionally concise. Email bodies are written to the
JSON file under data/ (git-ignored) and are not dumped to the console.
"""

import argparse
import cProfile
import pstats
import sys
import time

from . import api as api_module
from . import config as config_module
from . import dashboard as dashboard_module
from . import enrich as enrich_module
from . import index as index_module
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

    parser.add_argument(
        "--profile",
        metavar="FILE",
        help="Run under cProfile and write stats to FILE (e.g., profile.prof).",
    )

    parser.add_argument(
        "--benchmark",
        type=int,
        metavar="N",
        help="Run pipeline N times and print timing statistics (min/mean/max/stddev).",
    )

    parser.add_argument(
        "--dashboard",
        metavar="FILE",
        default=dashboard_module.DEFAULT_DASHBOARD,
        help=f"Generate static HTML dashboard at FILE (default: {dashboard_module.DEFAULT_DASHBOARD}).",
    )

    parser.add_argument(
        "--index",
        action="store_true",
        help="Update SQLite search index after processing (default: data/index.sqlite).",
    )

    parser.add_argument(
        "--index-path",
        default=index_module.DEFAULT_INDEX_PATH,
        help=f"Path to SQLite index file (default: {index_module.DEFAULT_INDEX_PATH}).",
    )

    parser.add_argument(
        "--rebuild-index",
        action="store_true",
        help="Rebuild the entire search index from the JSON output file.",
    )

    parser.add_argument(
        "--index-stats",
        action="store_true",
        help="Print search index statistics and exit.",
    )

    parser.add_argument(
        "--api",
        action="store_true",
        help="Start FastAPI web server for programmatic access.",
    )

    parser.add_argument(
        "--api-host",
        default="127.0.0.1",
        help="API server host (default: 127.0.0.1).",
    )

    parser.add_argument(
        "--api-port",
        type=int,
        default=8080,
        help="API server port (default: 8080).",
    )

    parser.add_argument(
        "--export-csv",
        metavar="FILE",
        help="Export threads to CSV file (requires --output or existing JSON).",
    )

    parser.add_argument(
        "--export-markdown",
        metavar="FILE",
        help="Export threads to Markdown file (requires --output or existing JSON).",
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


def _run_pipeline_once(args, labels, sync_state):
    """Run the full pipeline once (fetch + enrich + filter + write). Returns (threads, result)."""
    threads, result = pipeline.run_pipeline(
        max_results=args.max_results,
        label_ids=labels,
        sync_state=sync_state,
    )

    if args.incremental and sync_state is not None:
        state_module.save_state(sync_state, args.state)

    # Apply search/filter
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

    # AI enrichment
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

    # Write output
    if not args.no_write:
        pipeline.write_output(
            threads,
            output_path=args.output,
            generated_at=result.generated_at,
            max_results=args.max_results,
        )
        result.output_path = args.output
    else:
        result.output_path = "(not written)"

    return threads, result, filtered_out, ai_enriched


def _print_summary(result, filtered_out, ai_enriched, args, threads):
    """Print the standard pipeline summary."""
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


def _run_benchmark(args, labels, sync_state):
    """Run pipeline multiple times and print timing statistics."""
    times = []

    print(f"June Mail benchmark ({args.benchmark} runs)")

    for i in range(args.benchmark):
        # Reset state for each run if not incremental (to avoid cached effects)
        run_state = None
        if args.incremental and i == 0:
            run_state = sync_state
        elif args.incremental:
            run_state = state_module.SyncState()  # fresh state per run

        start = time.perf_counter()
        threads, result, filtered_out, ai_enriched = _run_pipeline_once(
            args, labels, run_state
        )
        elapsed = time.perf_counter() - start

        times.append(elapsed)

        if i == 0:
            # Print full summary only on first run
            _print_summary(result, filtered_out, ai_enriched, args, threads)
        else:
            print(f"  Run {i+1}/{args.benchmark}: {elapsed*1000:.1f} ms")

    if len(times) > 1:
        mean = sum(times) / len(times)
        variance = sum((t - mean) ** 2 for t in times) / len(times)
        stddev = variance ** 0.5
        print()
        print("Timing statistics:")
        print(f"  min:   {min(times)*1000:.1f} ms")
        print(f"  mean:  {mean*1000:.1f} ms")
        print(f"  max:   {max(times)*1000:.1f} ms")
        print(f"  stddev: {stddev*1000:.1f} ms")

    return 0


def _run_profiled(args, labels, sync_state, profile_path):
    """Run pipeline under cProfile and write .prof file."""
    print(f"June Mail profiling (output: {profile_path})")

    profiler = cProfile.Profile()
    profiler.enable()

    threads, result, filtered_out, ai_enriched = _run_pipeline_once(
        args, labels, sync_state
    )

    profiler.disable()
    profiler.dump_stats(profile_path)

    _print_summary(result, filtered_out, ai_enriched, args, threads)

    # Generate dashboard if requested
    if args.dashboard and threads:
        try:
            dashboard_module.write_dashboard(
                threads,
                output_path=args.dashboard,
                generated_at=result.generated_at,
                max_results=args.max_results,
            )
            print(f"Dashboard: {args.dashboard}")
        except Exception as exc:
            print(f"Dashboard generation failed: {exc}", file=sys.stderr)

    # Print top 20 functions by cumulative time
    stats = pstats.Stats(profile_path)
    stats.sort_stats("cumulative")
    print("\nTop 20 functions by cumulative time:")
    stats.print_stats(20)

    return 0


def main(argv=None):
    parser = _build_parser_with_config()
    args = parser.parse_args(argv)

    labels = tuple(args.labels) if args.labels else ("INBOX",)

    sync_state = None
    if args.incremental:
        if args.reset_state:
            sync_state = state_module.SyncState()
        else:
            sync_state = state_module.load_state(args.state)

    # Handle benchmark mode
    if args.benchmark and args.benchmark > 0:
        return _run_benchmark(args, labels, sync_state)

    # Handle profile mode
    if args.profile:
        return _run_profiled(args, labels, sync_state, args.profile)

    # Handle index stats (exit early)
    if args.index_stats:
        try:
            stats = index_module.get_stats(args.index_path)
            print("Search Index Statistics:")
            print(f"  Total threads: {stats['total_threads']}")
            print(f"  By category: {stats['by_category']}")
            print(f"  With deadline: {stats['with_deadline']}")
            print(f"  With action: {stats['with_action']}")
            print(f"  With attachment: {stats['with_attachment']}")
            print(f"  With link: {stats['with_link']}")
            print(f"  DB size: {stats['db_size_bytes']} bytes")
        except Exception as exc:
            print(f"Index stats failed: {exc}", file=sys.stderr)
            return 1
        return 0

    # Handle index rebuild (exit early)
    if args.rebuild_index:
        try:
            count = index_module.rebuild_from_json(args.output, args.index_path)
            print(f"Rebuilt index: {count} threads indexed at {args.index_path}")
        except Exception as exc:
            print(f"Index rebuild failed: {exc}", file=sys.stderr)
            return 1
        return 0

    # Handle API server (exit early, runs indefinitely)
    if args.api:
        print(f"Starting June Mail API on {args.api_host}:{args.api_port}")
        print("Press Ctrl+C to stop")
        import uvicorn
        uvicorn.run(api_module.app, host=args.api_host, port=args.api_port)
        return 0

    # Normal single run
    print("June Mail pipeline")

    try:
        threads, result, filtered_out, ai_enriched = _run_pipeline_once(
            args, labels, sync_state
        )
    except Exception as exc:
        print(f"\nPipeline failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    _print_summary(result, filtered_out, ai_enriched, args, threads)

    # Generate dashboard if requested
    if args.dashboard and threads:
        try:
            dashboard_module.write_dashboard(
                threads,
                output_path=args.dashboard,
                generated_at=result.generated_at,
                max_results=args.max_results,
            )
            print(f"Dashboard: {args.dashboard}")
        except Exception as exc:
            print(f"Dashboard generation failed: {exc}", file=sys.stderr)

    # Update search index if requested
    if args.index and threads:
        try:
            count = index_module.upsert_threads(threads, args.index_path)
            print(f"Index updated: {count} threads at {args.index_path}")
        except Exception as exc:
            print(f"Index update failed: {exc}", file=sys.stderr)

    # Export to CSV if requested
    if args.export_csv and threads:
        try:
            _export_csv(threads, args.export_csv)
            print(f"CSV export: {args.export_csv}")
        except Exception as exc:
            print(f"CSV export failed: {exc}", file=sys.stderr)

    # Export to Markdown if requested
    if args.export_markdown and threads:
        try:
            _export_markdown(threads, args.export_markdown, result.generated_at)
            print(f"Markdown export: {args.export_markdown}")
        except Exception as exc:
            print(f"Markdown export failed: {exc}", file=sys.stderr)

    return 0


def _export_csv(threads, output_path):
    """Export threads to CSV file."""
    import csv
    import os

    os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)

    fieldnames = [
        "thread_id", "subject", "category", "category_confidence",
        "message_count", "reply_count", "attachment_count",
        "latest_sender", "latest_date",
        "has_deadline", "has_action", "has_link",
        "link_count", "action_count", "deadline_count",
        "body_preview",
    ]

    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for t in threads:
            features = t.features
            writer.writerow({
                "thread_id": t.thread_id,
                "subject": t.subject,
                "category": t.category,
                "category_confidence": t.category_confidence,
                "message_count": t.message_count,
                "reply_count": t.reply_count,
                "attachment_count": t.attachment_count,
                "latest_sender": t.latest_sender,
                "latest_date": t.latest_date,
                "has_deadline": features.has_deadline,
                "has_action": features.has_action,
                "has_link": features.has_any_link,
                "link_count": features.link_count,
                "action_count": features.action_count,
                "deadline_count": features.deadline_count,
                "body_preview": (t.body[:200]).replace('\n', ' ') if t.body else '',
            })


def _export_markdown(threads, output_path, generated_at):
    """Export threads to Markdown file."""
    import os

    os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("# June Mail Export\n\n")
        f.write(f"Generated: {generated_at}\n")
        f.write(f"Total threads: {len(threads)}\n\n")

        for t in threads:
            features = t.features
            f.write(f"## {t.subject or '(no subject)'}\n\n")
            f.write(f"- **Thread ID:** {t.thread_id}\n")
            f.write(f"- **Category:** {t.category} ({t.category_confidence:.0%})\n")
            f.write(f"- **Messages:** {t.message_count}\n")
            f.write(f"- **Senders:** {', '.join(t.senders)}\n")
            f.write(f"- **Latest date:** {t.latest_date}\n")

            if features.has_deadline:
                f.write(f"- **Deadlines:** {features.deadline_count}\n")
            if features.has_action:
                f.write(f"- **Actions:** {features.action_count}\n")
            if features.has_any_link:
                f.write(f"- **Links:** {features.link_count}\n")
            if t.attachment_count:
                f.write(f"- **Attachments:** {t.attachment_count}\n")

            if t.ai:
                f.write(f"- **AI Sentiment:** {t.ai.sentiment}\n")
                f.write(f"- **AI Urgency:** {t.ai.urgency}\n")
                f.write(f"- **AI Summary:** {t.ai.summary}\n")

            f.write("\n---\n\n")


if __name__ == "__main__":
    raise SystemExit(main())
