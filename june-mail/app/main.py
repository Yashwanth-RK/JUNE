"""
June Mail entry point.

    cd ~/projects/JUNE/june-mail
    python -m app.main

Runs the deterministic pipeline: fetch, clean, group by thread,
extract metadata, and write JSON output to data/.

With --incremental, only messages newer than the last recorded sync
timestamp are processed. State lives in data/state.json (git-ignored).

Terminal output is intentionally concise. Email bodies are written to the
JSON file under data/ (git-ignored) and are not dumped to the console.
"""

import argparse
import sys

from . import pipeline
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

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)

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

    if args.incremental:
        print(f"Sync state: {args.state}")

    if not args.quiet:
        pipeline.print_thread_overview(threads)

    print(f"\nJSON output: {result.output_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
