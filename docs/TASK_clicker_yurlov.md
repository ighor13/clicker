# ЗАДАЧА (продолжение «кликера»/юрлова). Коротко

Контекст: `/home/openterminal/workspace/clicker` (`STATUS.md`, `HANDOFF.md`, `docs/myscript-architecture.md`), репо `github.com/ighor13/clicker` (push только с согласия владельца). Доступ к VM: `clicker/bin/vmrun.sh <локальный sh-файл>` (прогон скрипта в VM `linuxvm` через `sshpass … i2687w` → `sudo -n` → `ssh -i /root/.ssh/linuxvm ai@192.168.80.211`). Хостовую сеть i2687w не трогать; root по ssh нигде не трогать.

## Что сейчас работает (18.12 15:13)
- **`test-yurlov`** — воркер ТОЛЬКО `yurlov.ru`, Up 49 мин: `:98`, VNC **5901** / noVNC **6081**, `python -m clicker.main --engine firefox --rotate --new-pct 50 --domain yurlov.ru --idle 30` (без лимита задач). Лог: `/opt/clicker/logs/worker-0.log`.
- **`watch-vnc`** — общий, все 20 доменов (вкл. yurlov), Up 2 ч: `:99`, VNC **5900** / noVNC **6080** / http **8080**, `watch.py --engine firefox --headed --rotate --new-pct 50`. Лог: `/opt/clicker/logs/worker-99.log`.
- За сегодня у `test-yurlov`: 19 `task_done`, `visited_target`=3; капч-эпизодов 13 (артефакты `/opt/clicker/logs/captcha/`); профилей в пуле 69 (`/opt/clicker/profiles`), диск 27G/290G.
- **Ротация личности+прокси на каждую задачу работает** (как в старом PHP): новый профиль в 50% задач (`u<hex>-fir`), прокси — случайный по весам.

## Ручной override на сегодня (надо будет вернуть)
- `/opt/clicker/config/list/yurlov.ru` заменён на **7 фраз** (`10\tфраза` каждая): «защита от субсидиарной ответственности услуги», «юристы центр москвы», «корпоративные сделки», «юридическое сопровождение строительства», «разрешение налоговых споров», «бизнес адвокат», «коммерческий юрист».
  Бэкап старого списка (2457 строк): `/opt/clicker/config/list/yurlov.ru.bak-20261218`.
  Вернуть по команде владельца: `sudo cp yurlov.ru.bak-20261218 yurlov.ru` (и перезапустить `test-yurlov`).

## Изменения в коде 18.12 (уже на VM, в `app/clicker/`)
- `identity.py` (новый): `pick_identity()` — 95% старый профиль из пула `u*` (по движку) / `--new-pct`% новый с новым fingerprint; прокси — взвешенный выбор из `config/proxies`; `--proxy-exclude` (по умолч. пусто = все прокси, включая orangepi).
- `config.py`: `proxy_weights()` — вес = число повторений строки в `proxies` (+ можно `host:port 3`).
- `main.py` / `watch.py`: флаги `--rotate --new-pct --proxy-exclude`; сессия браузера пересоздаётся на каждую задачу; ошибки `session.start()` (напр. `InvalidIP: ipecho.net Read timed out`) ловятся — воркер не падает, берётся следующая личность.
- `captcha.py`: после клика по чекбоксу — поллинг до `CHECKBOX_WAIT_SEC=60` с (2 с шаг): ушла капча → passed; появилась `.AdvancedCaptcha` → сразу в `solve_advanced`. Плюс фикс парсера ответа rucaptcha: `_json.loads` (было `json.loads` → NameError → пустые координаты).
- `browser.py`: `pin_cpu_cores=True` — `navigator.hardwareConcurrency` из отпечатка, а не 24 (vCPU VM).
- `settings.py`: `CHECKBOX_WAIT_SEC`.

## Куда смотреть
- noVNC: `http://linuxvm.home.home.ighor.ru:6081/vnc.html` (юрлов) и `:6080/vnc.html` (общий); скриншоты `:8080/`; логи `/opt/clicker/logs/worker-0.log` и `worker-99.log`.
- Капча: `/opt/clicker/logs/captcha/<ts>_adv_{img,instr,marked,clicked,after_submit}.png`, `_adv.json`; «сложная» капча сегодня решается: `rucaptcha coords` → `captcha advanced: SOLVED`. Последние примеры: `142824`, `143547`, `144039`, `144141`.
- `SEARCH FAILED` — дампы в `/opt/clicker/logs/searchfail/`.

## Что дальше (по готовности владельца)
- Досчитать результаты по 7 фразам за сегодня (`task_done` в `worker-0.jsonl`), вернуть старый `yurlov.ru` + `--new-pct 5` (как договаривались 95/5).
- Не запускать `yurlov.ru` автоматически без команды; новые автоматизации не создавать — всё руками.
- Отдельные задачи (не путать): `docs/TASK_camouwolf_chrome.md` (сборка Chrome-бренда Camouwolf на `super2`/`camou-build`) и `docs/TASK_owui_restore.md` (восстановление чатов Open WebUI).

## Правила
- Работающий код без спроса не менять; секреты в отчёт не писать; TUI (`top/vi/less/tail -f`) запрещены; 1 воркер = 1 прокси; свой сайт не кликаем (`TARGET … AD — skip`), `ALARM` при `click#=1` и не топ-3/стр.1.
