"""The record of meetings already checked for transcripts.

A scan of a long date range sends one meeting-content request per meeting,
which is what Teams rate-limits. Keeping the answers lets a scan that runs
again send requests only for meetings whose answer can have changed.

The file holds the meeting-content responses: resource metadata such as drive
identifiers, file titles and links. It never holds transcript text. Nothing
here touches the network.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

FORMAT_VERSION = 1


class CheckedCache:
    """Meeting-content responses by thread id, with the time of each check."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.threads: dict[str, dict] = {}
        self.dirty = False

    @classmethod
    def load(cls, path: Path) -> "CheckedCache":
        """Read the cache. A missing or damaged file gives an empty cache."""
        cache = cls(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError:
            return cache
        except ValueError:
            cache.dirty = True  # not JSON: replace it on the next save
            return cache
        if isinstance(data, dict) and data.get("version") == FORMAT_VERSION and isinstance(data.get("threads"), dict):
            cache.threads = {
                k: v
                for k, v in data["threads"].items()
                if isinstance(v, dict) and isinstance(v.get("contents"), dict) and isinstance(v.get("checkedAt"), str)
            }
        else:
            cache.dirty = True  # replace a file in an unknown format on the next save
        return cache

    def get(self, thread_id: str) -> dict | None:
        """The cached entry, {"checkedAt": iso, "contents": {...}}, or None."""
        return self.threads.get(thread_id)

    def put(self, thread_id: str, contents: dict, checked_at: datetime | None = None) -> None:
        when = (checked_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
        self.threads[thread_id] = {"checkedAt": when.isoformat(), "contents": contents}
        self.dirty = True

    def save(self) -> None:
        """Write the cache if it changed. The write replaces the file in one step."""
        if not self.dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps({"version": FORMAT_VERSION, "threads": self.threads}), encoding="utf-8")
        os.replace(tmp, self.path)
        self.dirty = False
