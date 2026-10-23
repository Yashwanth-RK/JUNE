"""
Incremental sync state for June Mail.

Tracks what has already been processed so repeated runs can fetch only
new mail. State lives under data/ (git-ignored) and is a small JSON
file. No mailbox content is stored here, only message ids and the
newest timestamp seen per label.
"""

import json
import os

from .pipeline import BASE_DIR, DATA_DIR

DEFAULT_STATE_PATH = os.path.join(DATA_DIR, "state.json")

# Keep the processed-id set bounded so the state file cannot grow without
# limit. The timestamp is the primary incremental filter; the id set is a
# defensive check for messages that share a timestamp.
MAX_TRACKED_IDS = 2000

STATE_VERSION = 1


class SyncState:
    """
    Per-label record of the newest processed message and the ids seen.

    The timestamp is the source of truth for "what is new". The id set
    catches the edge case where several messages share the newest
    timestamp and a re-fetch would otherwise re-process them.
    """

    def __init__(self):
        # label -> {"last_timestamp_ms": int, "processed_message_ids": set}
        self._labels = {}

    def last_timestamp_ms(self, label):
        entry = self._labels.get(label)
        return entry["last_timestamp_ms"] if entry else 0

    def is_processed(self, label, message_id):
        entry = self._labels.get(label)
        return message_id in entry["processed_message_ids"] if entry else False

    def mark_processed(self, label, message_id, timestamp_ms):
        entry = self._labels.setdefault(
            label,
            {"last_timestamp_ms": 0, "processed_message_ids": []},
        )

        if timestamp_ms > entry["last_timestamp_ms"]:
            entry["last_timestamp_ms"] = timestamp_ms

        ids = entry["processed_message_ids"]

        if message_id not in ids:
            ids.append(message_id)

            if len(ids) > MAX_TRACKED_IDS:
                entry["processed_message_ids"] = ids[-MAX_TRACKED_IDS:]

    def to_dict(self):
        return {
            "version": STATE_VERSION,
            "labels": {
                label: {
                    "last_timestamp_ms": entry["last_timestamp_ms"],
                    "processed_message_ids": entry["processed_message_ids"],
                }
                for label, entry in self._labels.items()
            },
        }

    @classmethod
    def from_dict(cls, data):
        state = cls()

        for label, entry in data.get("labels", {}).items():
            state._labels[label] = {
                "last_timestamp_ms": entry.get("last_timestamp_ms", 0),
                "processed_message_ids": list(entry.get("processed_message_ids", [])),
            }

        return state


def load_state(path=DEFAULT_STATE_PATH):
    """Read state from disk. Returns an empty SyncState when missing or corrupt."""
    if not os.path.exists(path):
        return SyncState()

    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return SyncState()

    return SyncState.from_dict(data)


def save_state(state, path=DEFAULT_STATE_PATH):
    """Write state to disk, creating the parent directory if needed."""
    directory = os.path.dirname(path)

    if directory:
        os.makedirs(directory, exist_ok=True)

    with open(path, "w", encoding="utf-8") as handle:
        json.dump(state.to_dict(), handle, indent=2)

    return path
