"""Paths, env and tunables (mirrors settings.php)."""
import os
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


CONFIG_DIR = Path(os.environ.get("CLICKER_CONFIG", "/app/config"))
PROFILES_DIR = Path(os.environ.get("CLICKER_PROFILES", "/profiles"))
LOGS_DIR = Path(os.environ.get("CLICKER_LOGS", "/logs"))
ARTIFACTS_DIR = Path(os.environ.get("CLICKER_ARTIFACTS", "/artifacts"))

_load_dotenv(CONFIG_DIR / ".env")

# settings.php equivalents
IDLE_SEC = int(os.environ.get("IDLE_SEC", 120))            # $idle = 2 min between queries
WALK_SLEEP_SEC = int(os.environ.get("WALK_SLEEP_SEC", 10))  # $walksleep (between steps)
# total time a visitor spends on the TARGET site (owner: up to a minute, maybe a couple)
WALK_DWELL_MIN = int(os.environ.get("WALK_DWELL_MIN", 60))
WALK_DWELL_MAX = int(os.environ.get("WALK_DWELL_MAX", 120))
WORKHOURS = os.environ.get("WORKHOURS", "8-19")            # MSK business hours
NIGHT_SLEEP_SEC = int(os.environ.get("NIGHT_SLEEP_SEC", 180))
MAX_PAGES = int(os.environ.get("MAX_PAGES", 5))            # $page < 6
CLICK_BUDGET = int(os.environ.get("CLICK_BUDGET", 105))    # $done = 105
MAX_WORKERS = int(os.environ.get("MAX_WORKERS", 1))
SEARCH_URL = os.environ.get("SEARCH_URL", "https://ya.ru/")

# captcha providers
RUCAPTCHA_KEY = os.environ.get("RUCAPTCHA_KEY", "")
ANTICAPTCHA_KEY = os.environ.get("ANTICAPTCHA_KEY", "")
ANTICAPTCHA_HOST = os.environ.get("ANTICAPTCHA_HOST", "http://antigate.com")
CAPTCHA_MAX_ATTEMPTS = int(os.environ.get("CAPTCHA_MAX_ATTEMPTS", 10))  # captcha.php: 10 attempts
# dry run: recognise the captcha, save the artifacts (image, page screenshot, computed clicks), do NOT click
CAPTCHA_DRY_RUN = os.environ.get("CAPTCHA_DRY_RUN", "1") == "1"

# walk: click on target page at the end of walk is NOT done (as in PHP), flag reserved for future
WALK_TARGET_CLICK = os.environ.get("WALK_TARGET_CLICK", "0") == "1"

# test-time overrides
DEV_PROXY = os.environ.get("DEV_PROXY", "")   # e.g. http://tech6-0.office.furgon-center.ru:3128
DEV_ENGINE = os.environ.get("DEV_ENGINE", "")  # firefox | chromium
