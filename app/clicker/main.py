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
from .identity import NEW_PROFILE_PCT, pick_identity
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
                 idle: int, one_pass: bool,
                 rotate: bool = False, new_pct: int = NEW_PROFILE_PCT, proxy_exclude: str = ""):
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
        self.rotate = rotate
        self.new_pct = new_pct
        self.proxy_exclude = proxy_exclude
        self.log = Logger(idx)

    def _start_session(self, profile: dict, proxy: str | None):
        self.log.log(f"worker {self.idx}: profile {profile['id']} engine={profile['engine']} proxy={proxy}")
        return BrowserSession(profile, self.pm, proxy=proxy)

    async def run(self):
        pid = self.profile_id or f"w{self.idx}-{self.engine[:3]}"
        sc = Scenario(self.cfg, self.log)
        session = None
        page = None
        profile = None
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
                    if self.rotate:
                        # PHP: proxy() + selectuser()/newuser() — новая личность и новый прокси на каждую задачу
                        if session is not None:
                            try:
                                await session.stop()
                            except Exception:
                                pass
                            session = None
                        try:
                            profile, px = pick_identity(self.pm, self.cfg, self.engine, self.log,
                                                        new_pct=self.new_pct, exclude=self.proxy_exclude)
                        except Exception as e:  # noqa: BLE001
                            self.log.log(f"rotate: pick_identity failed {e!r}")
                            self.log.event("task_error", phrase=task.phrase, domain=task.domain, error=repr(e))
                            continue
                        session = self._start_session(profile, px)
                        try:
                            await session.start()
                            page = await session.new_page()
                        except Exception as e:  # noqa: BLE001
                            # плохой/медленный прокси и т.п. — не валим воркер, идём к следующей задаче
                            self.log.log(f"rotate: browser start failed ({e!r}); next task")
                            self.log.event("task_error", phrase=task.phrase, domain=task.domain, error=repr(e))
                            try:
                                await session.stop()
                            except Exception:
                                pass
                            session = None
                            await asyncio.sleep(2)
                            continue
                    elif session is None:
                        profile = self.pm.get_or_create(pid, engine=self.engine, proxy=self.proxy)
                        session = self._start_session(profile, self.proxy)
                        await session.start()
                        page = await session.new_page()
                    try:
                        stats = await sc.run_task(session, page, task)
                        self.pm.touch(profile, visits=1)
                        self.log.event("task_done", phrase=task.phrase, domain=task.domain,
                                       profile=profile["id"], **stats)
                    except CaptchaFound as e:
                        self.log.log(f"CAPTCHA on {e}; skipping task")
                        self.log.event("task_skipped_captcha", phrase=task.phrase, domain=task.domain,
                                       profile=profile["id"])
                        await sc.dump_page_state(page, "skip_captcha", phrase=task.phrase,
                                                 reason=f"captcha: {e}")
                        self.pm.touch(profile, errors=1)
                        try:
                            page = await session.new_page()
                        except Exception:
                            pass
                    except SearchFailed as e:
                        self.log.log(f"SEARCH FAILED ({e}); skipping task")
                        self.log.event("task_skipped_searchfail", phrase=task.phrase, domain=task.domain,
                                       profile=profile["id"])
                        self.pm.touch(profile, errors=1)
                    except Exception as e:  # noqa: BLE001
                        self.log.log(f"task error: {e!r}")
                        self.log.event("task_error", phrase=task.phrase, domain=task.domain, error=repr(e))
                        # скриншот/HTML/JSON состояния страницы на ошибке (таймаут и т.п.)
                        try:
                            await sc.dump_page_state(page, "error", phrase=task.phrase,
                                                     reason=repr(e)[:300])
                        except Exception:
                            pass
                        self.pm.touch(profile, errors=1)
                    if self.task_limit is not None and n >= self.task_limit:
                        return
                    await asyncio.sleep(self.idle)
                if self.one_pass:
                    return
        finally:
            if session is not None:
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
    ap.add_argument("--rotate", action="store_true",
                    help="новая личность+прокси на каждую задачу (как в PHP: старый профиль 95%% / новый 5%%)")
    ap.add_argument("--new-pct", type=int, default=NEW_PROFILE_PCT,
                    help="вероятность нового профиля в режиме --rotate, %% (по умолчанию 5)")
    ap.add_argument("--proxy-exclude", default="",
                    help="подстроки прокси, которые не брать при ротации (через запятую); по умолч. пусто — все прокси")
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
                   idle=args.idle, one_pass=args.one_pass,
                   rotate=args.rotate, new_pct=args.new_pct, proxy_exclude=args.proxy_exclude)
        workers.append(w)
    await asyncio.gather(*(w.run() for w in workers))


if __name__ == "__main__":
    asyncio.run(amain())
