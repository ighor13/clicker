"""Worker entrypoint: python -m clicker.main [--engine firefox|chromium] [--profile id] [--tasks N]"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import os
import random
from zoneinfo import ZoneInfo

from .browser import BrowserSession
from .config import Config, Task
from .logs import Logger
from .profiles import ProfileManager
from .scenario import CaptchaFound, Scenario, SearchFailed
from .settings import (IDLE_SEC, WORKHOURS, NIGHT_SLEEP_SEC, MAX_WORKERS,
                       DEV_PROXY, DEV_ENGINE)

MSK = ZoneInfo("Europe/Moscow")


def in_workhours() -> bool:
    try:
        a, b = WORKHOURS.split("-")
        h = dt.datetime.now(MSK).hour
        return int(a) <= h <= int(b)
    except Exception:
        return True


class Worker:
    def __init__(self, idx: int, cfg: Config, tasks: list[Task], pm: ProfileManager,
                 engine: str, proxy: str | None, profile_id: str | None, task_limit: int | None,
                 idle: int, one_pass: bool):
        self.idx = idx
        self.cfg = cfg
        self.tasks = tasks
        self.pm = pm
        self.engine = engine
        self.proxy = proxy
        self.profile_id = profile_id
        self.task_limit = task_limit
        self.idle = idle
        self.one_pass = one_pass
        self.log = Logger(idx)

    async def run(self):
        pid = self.profile_id or f"w{self.idx}-{self.engine[:3]}"
        profile = self.pm.get_or_create(pid, engine=self.engine, proxy=self.proxy)
        self.log.log(f"worker {self.idx}: profile {profile['id']} engine={profile['engine']} proxy={profile.get('proxy')}")
        sc = Scenario(self.cfg, self.log)
        session = BrowserSession(profile, self.pm, proxy=self.proxy)
        await session.start()
        page = await session.new_page()
        n = 0
        try:
            while True:
                for task in self.tasks:
                    if not in_workhours():
                        self.log.log("outside workhours, sleeping")
                        await asyncio.sleep(NIGHT_SLEEP_SEC)
                        continue
                    if self.task_limit is not None and n >= self.task_limit:
                        return
                    n += 1
                    try:
                        stats = await sc.run_task(session, page, task)
                        self.pm.touch(profile, visits=1)
                        self.log.event("task_done", phrase=task.phrase, domain=task.domain, **stats)
                    except CaptchaFound as e:
                        self.log.log(f"CAPTCHA on {e}; skipping task")
                        self.log.event("task_skipped_captcha", phrase=task.phrase, domain=task.domain)
                        self.pm.touch(profile, errors=1)
                        try:
                            page = await session.new_page()
                        except Exception:
                            pass
                    except SearchFailed as e:
                        self.log.log(f"SEARCH FAILED ({e}); skipping task")
                        self.log.event("task_skipped_searchfail", phrase=task.phrase, domain=task.domain)
                        self.pm.touch(profile, errors=1)
                    except Exception as e:  # noqa: BLE001
                        self.log.log(f"task error: {e!r}")
                        self.log.event("task_error", phrase=task.phrase, domain=task.domain, error=repr(e))
                        self.pm.touch(profile, errors=1)
                    if self.task_limit is not None and n >= self.task_limit:
                        return
                    await asyncio.sleep(self.idle)
                if self.one_pass:
                    return
        finally:
            await session.stop()


async def amain():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default=DEV_ENGINE or "", help="firefox|chromium (default: profile's)")
    ap.add_argument("--profile", default="", help="profile id (default: w<idx>-<engine>)")
    ap.add_argument("--proxy", default=DEV_PROXY or "", help="http://host:port (default: from profile)")
    ap.add_argument("--workers", type=int, default=MAX_WORKERS)
    ap.add_argument("--tasks", type=int, default=None, help="stop after N tasks per worker")
    ap.add_argument("--idle", type=int, default=IDLE_SEC)
    ap.add_argument("--one-pass", action="store_true")
    ap.add_argument("--domain", default="", help="only tasks for this domain, e.g. furgon-center.ru")
    args = ap.parse_args()

    cfg = Config()
    tasks = cfg.build_tasks(shuffle=True)
    if args.domain:
        tasks = [t for t in tasks if t.domain == args.domain]
    print(f"config: {len(cfg.domains)} domains, {len(tasks)} weighted tasks, {len(cfg.proxies)} proxies")
    pm = ProfileManager()
    workers = []
    for i in range(args.workers):
        engine = args.engine or "firefox"
        w = Worker(i, cfg, tasks, pm, engine=engine, proxy=(args.proxy or None),
                   profile_id=(args.profile or None), task_limit=args.tasks,
                   idle=args.idle, one_pass=args.one_pass)
        workers.append(w)
    await asyncio.gather(*(w.run() for w in workers))


if __name__ == "__main__":
    asyncio.run(amain())
