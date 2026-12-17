"""Loading of the PHP-era config files: list/list.clk, list/<domain>, proxies, dont.touch, black.clk."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .settings import CONFIG_DIR


@dataclass
class Domain:
    host: str
    target: str = "/"
    phrases: list[tuple[str, int]] = field(default_factory=list)


@dataclass
class Task:
    domain: str
    phrase: str
    target: str


class Config:
    def __init__(self, cfg_dir: Path | str | None = None):
        self.dir = Path(cfg_dir) if cfg_dir else CONFIG_DIR
        self.list_dir = self.dir / "list"
        self.domains: dict[str, Domain] = {}
        self.proxies: list[str] = []
        self.dont_touch: list[str] = []
        self.black: list[str] = []
        self.warnings: list[str] = []
        self.load()

    # -- loading ----------------------------------------------------------
    def load(self) -> None:
        self.domains.clear()
        names = self._read_lines(self.list_dir / "list.clk")
        for host in names:
            host = host.strip().lower()
            if not host:
                continue
            d = Domain(host=host)
            path = self.list_dir / host
            if not path.exists():
                self.warnings.append(f"list file missing for {host}")
                self.domains[host] = d
                continue
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            if lines:
                d.target = lines[0].strip() or "/"
            for line in lines[1:]:
                if not line.strip():
                    continue
                parts = line.split("\t")
                if len(parts) < 2:
                    continue
                try:
                    cnt = max(1, int(parts[0]))
                except ValueError:
                    cnt = 1
                d.phrases.append((parts[1].strip(), cnt))
            self.domains[host] = d

        self.proxies = [p for p in (x.strip() for x in self._read_lines(self.dir / "proxies")) if p]
        self.dont_touch = [x.strip().lower() for x in self._read_lines(self.list_dir / "dont.touch") if x.strip()]
        self.black = [x.strip().lower() for x in self._read_lines(self.list_dir / "black.clk") if x.strip()]

    def _read_lines(self, path: Path) -> list[str]:
        if not path.exists():
            return []
        return path.read_text(encoding="utf-8", errors="replace").splitlines()

    # -- tasks ------------------------------------------------------------
    def build_tasks(self, shuffle: bool = True) -> list[Task]:
        """Mirror of $search[] in MyScript.php: each phrase repeated `count` times."""
        tasks: list[Task] = []
        for host, d in self.domains.items():
            for phrase, cnt in d.phrases:
                for _ in range(cnt):
                    tasks.append(Task(domain=host, phrase=phrase, target=d.target))
        if shuffle:
            random.shuffle(tasks)
        return tasks

    # -- helpers ----------------------------------------------------------
    def is_dont_touch(self, url: str) -> bool:
        u = url.lower()
        return any(x in u for x in self.dont_touch)

    def is_black(self, url: str) -> bool:
        u = url.lower()
        return any(x in u for x in self.black)

    def proxy_url(self, proxy: str) -> str:
        """'host:port' -> 'http://host:port' (add :3128 if a port was omitted)."""
        p = proxy.strip()
        if p.startswith("http://") or p.startswith("https://"):
            return p
        if ":" not in p:
            p = p + ":3128"
        return "http://" + p

    def proxies_with_port(self) -> list[str]:
        out = []
        for p in self.proxies:
            out.append(self.proxy_url(p))
        return out
