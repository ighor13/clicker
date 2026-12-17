"""JSONL logs (append-only) + human-readable worker log (like msg() in PHP)."""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from .settings import LOGS_DIR

MSK = ZoneInfo("Europe/Moscow")


class Logger:
    def __init__(self, worker_id: int, logs_dir: Path | None = None):
        self.worker_id = worker_id
        self.dir = Path(logs_dir) if logs_dir else LOGS_DIR
        self.dir.mkdir(parents=True, exist_ok=True)
        self._jsonl = self.dir / f"worker-{worker_id}.jsonl"
        self._txt = self.dir / f"worker-{worker_id}.log"

    def _now(self) -> str:
        return dt.datetime.now(MSK).isoformat(timespec="seconds")

    def log(self, msg: str) -> None:
        line = f"{self._now()} : {msg}"
        print(line, flush=True)
        try:
            with open(self._txt, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def event(self, kind: str, **payload) -> None:
        rec = {"ts": self._now(), "worker": self.worker_id, "kind": kind, **payload}
        try:
            with open(self._jsonl, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass
