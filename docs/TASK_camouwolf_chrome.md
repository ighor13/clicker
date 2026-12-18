# ЗАДАЧА: пересобрать Camouwolf с брендом «Google Chrome»

> Промпт для отдельного контекста. Ты работаешь **только на этой машине** (её выделил владелец).
> Никаких подключений к другим серверам/машинам не делай — доступов к ним нет и они не нужны.

## 1. Цель

Собрать из исходников антидетект-браузер **Camouwolf** (Chromium 158) так, чтобы он представлялся как **Google Chrome**,
а не как «Chromium».

У стокового Camouwolf 158.0.8127.36 (снято с Windows-отпечатка) сейчас так:

```
sec-ch-ua: "Not.A/Brand";v="24", "Chromium";v="158"
sec-ch-ua-mobile: ?0
sec-ch-ua-platform: "Windows"
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36
```
```
navigator.userAgentData.brands = [{Not.A/Brand, 24}, {Chromium, 158}]
getHighEntropyValues().fullVersionList = [{Not.A/Brand, 24.0.0.0}, {Chromium, 158.0.8127.36}]
uaFullVersion = 158.0.8127.36 ; platformVersion = 15.0.0 ; architecture x86, bitness 64, wow64 false, model ""
window.chrome = [loadTimes, csi, app]; PDF-плагины (Chrome/Chromium/Edge/WebKit PDF Viewer) есть
canPlayType: avc1=probably, aac=probably, vp9=probably, hevc=probably, mp4=maybe; pdfViewerEnabled=true
navigator.vendor = Google Inc.; navigator.platform = Win32
```
UA-строка уже «Chrome», но **в client hints (HTTP-заголовок `Sec-CH-UA` и JS `userAgentData.brands` / `fullVersionList`)
нет бренда `Google Chrome`** — это и есть отличие от настоящего Chrome.

Официально бренд Google Chrome — фича Camouwolf Pro (не запущен, подписка с lease), но **Camouwolf — open source**.
Нужна своя сборка с брендом `Google Chrome` (только для внутреннего использования владельца; «Google Chrome» — торговая марка
Google, поэтому никуда не публиковать и не раздавать).

## 2. Исходники и сборка (github.com/CamouBrowser/camouwolf)

- Ветка `main`, релизная ветка `release-158-1` (Chromium 158). Патч-серия — `browser/patches/`, описание каждого патча — `docs/PATCHES.md`,
  пин Chromium — `browser/upstream.sh`. Патч **`0003`** — «User agent and client hints, in script and in headers» — формирует
  `Sec-CH-UA*` и `userAgentData` (там сейчас только `Chromium` + GREASE).
- Сборка (только Linux x86_64): `bash browser/scripts/build.sh` — синк Chromium на пине, применение серии патчей, компиляция.
  Холодная сборка: ~**100 ГБ диска**, **несколько часов**. Тёплая пересборка после правки патча: 10–20 мин
  (`bash scripts/build-camouwolf-incremental.sh`). Упаковка: `bash scripts/release-camouwolf.sh --target linux --no-release` → `browser/dist/`.
- Правка патчей — см. `AGENTS.md` (раздел «Changing a patch»), в шапке `browser/scripts/build.sh` — переменные, ограничивающие CPU/диск/скорость загрузки.
- Лончер — пакет `camoucore` (импорт `camoucore.camouwolf.async_api`, класс `AsyncCamouwolf`), браузер ставится `python -m camoucore.camouwolf fetch`.

## 3. Машина

**2×Xeon E5-2697v2 (24 ядра / 48 потоков), 400 ГБ RAM, «дофига дисков», FreeBSD.** Доступы — у владельца (спроси: хост/IP, пользователь,
пароль или ключ, есть ли sudo/root). Никакие другие машины не касайся.

1. Проверь, что есть для виртуализации: `vm-bhyve` / `bhyve` (или можно ли доустановить `pkg install vm-bhyve`), сколько свободно на ZFS.
   **Существующую сеть хоста не ломать** (только аддитивно: VM и её сеть).
2. Подними Linux-VM (Ubuntu 24.04 LTS): **16 vCPU, 32–48 ГБ RAM, диск ≥ 250 ГБ** (лучше 300), доступ по ssh-ключу; внутри — `git`, `python3`, `curl`, `sudo`.
3. Из VM нужен интернет: `chromium.googlesource.com`, `github.com`, репозитории Ubuntu. Если прямого доступа нет — уточни у владельца прокси.
4. Правила окружения: пароли ssh — через `sshpass`; без интерактивных TUI (`vi`, `less`, `top`, `tail -f` и т.п.);
   git-коммиты/пуши — только с явного согласия владельца; пароли и ключи в отчёт и в файлы задачи не писать.

## 4. Что сделать

1. Клонируй camouwolf, прочитай `README.md`, `AGENTS.md`, `docs/PATCHES.md`, `browser/patches/0003-*`, `browser/scripts/build.sh`.
2. Запусти холодную сборку как есть (`bash browser/scripts/build.sh`) — убедись, что собирается (это часы; логи сохраняй).
3. **Правка бренда** (патч `0003` и, если нужно, C++-слой, отдающий client hints):
   - `Sec-CH-UA` и `navigator.userAgentData.brands` должны содержать `"Google Chrome";v="158"` рядом с `"Chromium";v="158"` и GREASE-брендом
     (как у настоящего Chrome; порядок задаётся GREASE-сидом — главное наличие `Google Chrome` с той же мажорной версией);
   - `fullVersionList` должен содержать `{"brand":"Google Chrome","version":"158.0.8127.36"}` (плюс `Chromium`/GREASE);
   - `uaFullVersion`, `platformVersion`, `architecture`, `bitness`, `wow64`, `model`, `platform` — не ломать;
   - `navigator.userAgent` остаётся `… Chrome/158.0.0.0 Safari/537.36`;
   - ничего лишнего не менять (остальные патчи не трогать).
4. Пересобери инкрементально, упакуй бинарник/архив (`release-camouwolf.sh --target linux --no-release`).
5. **Проверка (обязательна, до отчёта).** Запусти собранный бинарник через `camoucore.camouwolf.async_api.AsyncCamouwolf`
   (путь к бинарю — параметр `executable_path=` или переменная окружения camoucore; найди точное имя в `camoucore/camouwolf`),
   локальный http-сервер на `127.0.0.1` и страницу; выведи JSON:
   - HTTP-заголовки запроса: `sec-ch-ua`, `sec-ch-ua-full-version-list` (если есть), `sec-ch-ua-platform`, `user-agent`, `accept-language`;
   - JS: `navigator.userAgent`, `navigator.platform`, `navigator.vendor`, `navigator.userAgentData.brands`,
     `getHighEntropyValues(['fullVersionList','platformVersion','architecture','bitness','model','wow64','uaFullVersion'])`,
     `window.chrome`, `navigator.plugins`, `canPlayType` (avc1/aac/vp9/hevc), `pdfViewerEnabled`,
     `hardwareConcurrency`, `deviceMemory`, `languages`.
   **Критерий приёмки:** в `sec-ch-ua` и в `userAgentData.brands` / `fullVersionList` есть **`Google Chrome`**;
   всё остальное консистентно (версия 158 везде; при запуске с `pin_cpu_cores=True` `hardwareConcurrency` = значение из отпечатка,
   а не число ядер хоста). Покажи «до» (цифры из раздела 1) и «после».
6. Сделай короткий README: как пересобрать, как запускать с этим бинарником (env/параметр), как откатиться на стоковый Camouwolf.

## 5. Что сдать (deliverables)

1. **Архив/бинарник** собранного браузера + его **sha256** и размер; путь к файлу на машине.
2. **JSON замера «после»** (те же поля, что в разделе 1) + рядом «до».
3. **Патч**: `git diff` правки (`browser/patches/0003-*`, при необходимости C++) — текстом (или файлом).
4. **Точные команды**: (а) пересобрать, (б) запустить с этим бинарником, (в) откатиться на стоковый Camouwolf.
5. Короткий отчёт (10–20 строк): что делал, сколько заняло, где были грабли, что осталось.
   Всё сложить в каталог `~/camouwolf-chrome/` **на этой машине** (архив, лог сборки, замеры, `diff`, `README.md`, `REPORT.md`)
   и напечатать пути + `sha256sum` архива.
   **Крупные файлы (сотни МБ) в чат не выводить** — только пути и sha256; архив остаётся на диске,
   владелец сам заберёт его по ssh/scp/sftp. Никаких upload-ов на сторонние хостинги.

## 6. Ограничения

- Работать **только на этой машине**; никаких подключений к другим серверам/машинам.
- Сеть и существующие сервисы хоста не ломать (только аддитивно: VM + её сеть).
- Не публиковать сборку (торговая марка Google) — только для внутреннего использования владельца.
- Не коммитить/не пушить в git без явного согласия владельца; секреты в отчёт не писать.
- Если упёрся в блокер (нет места, сборка не идёт, нужен прокси, нет доступа) — сообщить владельцу конкретно: что именно нужно и сколько.
