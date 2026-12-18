"""Identity rotation — port of the PHP `proxy()` / `selectuser()` / `newuser()` logic.

Per task:
  * proxy   — random one from config `proxies`, WEIGHTED: repeated lines in the file = weight
              (as in the old PHP `rand(1, count($proxies))`); explicit weight may be given on the line
              (`host:port 3`), see Config.proxy_weights();
  * profile — with ~95 % probability a random OLD profile from the pool (same engine),
              otherwise a NEW profile with a freshly generated fingerprint (5 % by default).
"""
from __future__ import annotations

import random

NEW_PROFILE_PCT = 5          # PHP: rand(0,100) <= 95 -> old user, else new user
POOL_PREFIX = "u"            # only profiles named u* (u1-firefox, u<hex>-firefox, ...) take part in rotation


def _excluded(proxy: str, exclude: str) -> bool:
    if not exclude:
        return False
    p = proxy.lower()
    return any(x.strip().lower() in p for x in exclude.split(",") if x.strip())


def proxy_pool(cfg, exclude: str = "") -> list[tuple[str, int]]:
    """[(url, weight)] — все прокси из файла (платные и бесплатные), если явно не исключены."""
    return [(u, w) for (u, w) in cfg.proxy_weights() if not _excluded(u, exclude)]


def pool_ids(pm, engine: str, prefix: str = POOL_PREFIX) -> list[str]:
    out: list[str] = []
    for pid in pm.list_ids():
        if prefix and not pid.startswith(prefix):
            continue
        try:
            prof = pm.load(pid)
        except Exception:
            continue
        if prof.get("engine") == engine:
            out.append(pid)
    return out


def pick_identity(pm, cfg, engine: str, log, new_pct: int = NEW_PROFILE_PCT,
                  exclude: str = ""):
    """-> (profile dict, proxy url or None)."""
    pool = pool_ids(pm, engine)
    if pool and random.randint(0, 100) > new_pct:
        prof = pm.load(random.choice(pool))
        kind = "OLD"
    else:
        prof = pm.create(engine, proxy=None)
        kind = "NEW"
    px = None
    pp = proxy_pool(cfg, exclude)
    if pp:
        urls = [u for u, _ in pp]
        weights = [w for _, w in pp]
        px = random.choices(urls, weights=weights, k=1)[0]
    log.log(f"identity: {kind} profile={prof['id']} ({prof.get('fingerprint', {}).get('browser', '?')}) "
            f"proxy={px} (pool={len(pool)} profiles, {len(pp)} proxies, weight={sum(w for _, w in pp)})")
    return prof, px
