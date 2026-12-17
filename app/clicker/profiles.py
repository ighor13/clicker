"""Profile store: one directory per user (browser user_data_dir + profile.json with fixed identity)."""
from __future__ import annotations

import datetime as dt
import json
import secrets
from pathlib import Path
from typing import Optional

from .settings import PROFILES_DIR, DEV_ENGINE

ENGINES = ("firefox", "chromium")


class ProfileManager:
    def __init__(self, root: Path | str | None = None):
        self.root = Path(root) if root else PROFILES_DIR
        self.root.mkdir(parents=True, exist_ok=True)

    # -- low level --------------------------------------------------------
    @staticmethod
    def _dir_for(pid: str, root: Path) -> Path:
        return root / pid

    def _profile_file(self, pid: str) -> Path:
        return self.root / pid / "profile.json"

    def exists(self, pid: str) -> bool:
        return self._profile_file(pid).exists()

    def load(self, pid: str) -> dict:
        return json.loads(self._profile_file(pid).read_text(encoding="utf-8"))

    def save(self, profile: dict) -> None:
        p = self._profile_file(profile["id"])
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)

    def list_ids(self) -> list[str]:
        return sorted(d.name for d in self.root.iterdir() if (d / "profile.json").exists())

    # -- public -----------------------------------------------------------
    def create(self, engine: str, proxy: Optional[str] = None, pid: str | None = None) -> dict:
        """Create a new profile with a fingerprint that is generated ONCE and stored forever."""
        if engine not in ENGINES:
            raise ValueError(f"engine must be one of {ENGINES}")
        from .browser import gen_fingerprint  # late import (needs camou)core

        pid = pid or f"u{secrets.token_hex(4)}-{engine[:3]}"
        if self.exists(pid):
            raise FileExistsError(pid)
        fp = gen_fingerprint(engine)
        profile = {
            "id": pid,
            "engine": engine,
            "proxy": proxy,
            "fingerprint": fp,
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "last_used_at": None,
            "stats": {"visits": 0, "errors": 0},
            "status": "active",
        }
        (self.root / pid / "data").mkdir(parents=True, exist_ok=True)
        self.save(profile)
        return profile

    def get_or_create(self, pid: str, engine: str | None = None, proxy: str | None = None) -> dict:
        if self.exists(pid):
            return self.load(pid)
        return self.create(engine or DEV_ENGINE or "firefox", proxy=proxy, pid=pid)

    def touch(self, profile: dict, visits: int = 0, errors: int = 0) -> None:
        prof = self.load(profile["id"]) if self.exists(profile["id"]) else profile
        prof["last_used_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        st = prof.setdefault("stats", {"visits": 0, "errors": 0})
        st["visits"] = st.get("visits", 0) + visits
        st["errors"] = st.get("errors", 0) + errors
        self.save(prof)

    def data_dir(self, pid: str) -> Path:
        return self.root / pid / "data"
