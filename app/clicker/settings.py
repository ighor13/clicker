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
CHECKBOX_WAIT_SEC = int(os.environ.get("CHECKBOX_WAIT_SEC", 60))  # сколько ждать виджет после клика по чекбоксу (спиннер -> галочка или силуэты)
# dry run: recognise the captcha, save the artifacts (image, page screenshot, computed clicks), do NOT click
CAPTCHA_DRY_RUN = os.environ.get("CAPTCHA_DRY_RUN", "1") == "1"

# walk: click on target page at the end of walk is NOT done (as in PHP), flag reserved for future
WALK_TARGET_CLICK = os.environ.get("WALK_TARGET_CLICK", "0") == "1"

# test-time overrides
DEV_PROXY = os.environ.get("DEV_PROXY", "")   # e.g. http://tech6-0.office.furgon-center.ru:3128
DEV_ENGINE = os.environ.get("DEV_ENGINE", "")  # firefox | chromium

# --- таймауты (18.12.2026: прокси ушли на 4G — orangepi и подобные, страницы грузятся медленно) ---
# было: goto 60000, load_state/go_back 30000, ожидание блоков выдачи 25000
GOTO_TIMEOUT_MS = int(os.environ.get("GOTO_TIMEOUT_MS", 150000))          # page.goto (ya.ru, страница выдачи, paging)
NAV_TIMEOUT_MS = int(os.environ.get("NAV_TIMEOUT_MS", 60000))            # wait_for_load_state / go_back / клики по ссылкам
SEARCH_INPUT_TIMEOUT_MS = int(os.environ.get("SEARCH_INPUT_TIMEOUT_MS", 60000))  # ждать поле поиска на ya.ru
SERP_READY_TIMEOUT_MS = int(os.environ.get("SERP_READY_TIMEOUT_MS", 60000))      # ждать появления блоков выдачи после Enter
LOAD_STATE_TIMEOUT_MS = int(os.environ.get("LOAD_STATE_TIMEOUT_MS", 90000))        # ждать событие load после goto ya.ru (мягко)
NETWORK_IDLE_TIMEOUT_MS = int(os.environ.get("NETWORK_IDLE_TIMEOUT_MS", 15000))   # best-effort networkidle (у Яндекса всегда есть фоновые запросы)
