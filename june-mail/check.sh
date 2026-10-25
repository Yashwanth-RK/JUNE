#!/usr/bin/env bash
set -u

cd "$(dirname "$0")"
REPORT="check-report.txt"

{
    echo "=== JUNE MAIL CHECK ==="
    date
    echo
    echo "=== GIT STATUS ==="
    git status --short
    echo
    echo "=== DIFF SUMMARY ==="
    git diff --stat
    echo
    echo "=== SCORING FILES ==="
    for f in app/importance.py tests/test_importance.py; do
        if [ -f "$f" ]; then echo "PRESENT: $f"; else echo "MISSING: $f"; fi
    done
    echo
    echo "=== FULL OFFLINE TEST SUITE ==="
    ../.venv/bin/python -m pytest -q -rA
    echo "PYTEST_EXIT_CODE=$?"
} > "$REPORT" 2>&1

tail -n 25 "$REPORT"
echo
echo "Full report saved to: $REPORT"
