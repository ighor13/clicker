# ЗАДАЧА: восстановить удалённые чаты Open WebUI (пользователь ighor@ighor.ru)

## Что случилось
18.12.2026 ~14:55 я неверно понял «почисти все ветки диалога» и через API Open WebUI 0.14.0 удалил **256 чатов** (253 + 3 архивных) пользователя **ighor@ighor.ru** (`f4476a0f-f12e-4128-b590-ecf86ac8af03`, admin, это же наш токен).
В 0.14.0 `delete_chat_by_id_and_user_id` — **hard delete** (`DELETE FROM chat`, `chat_message`, `chat_view_state`, теги) — корзины и restore-API нет.
Другие пользователи не пострадали (50 чатов на месте: mbalueva 13, danila@furgon-center.ru 20, amotoiru24 13, sova-spb — 4).

## Текущее состояние (проверено)
- В БД сейчас 60 чатов; у ighor осталось 10 (Clicker Migration, «Camou* сборка», Text Generator, furgon-center Semantic Collection, Yandex Webmaster PHP Script, Update Rush Analytics CSV Input, FreeBSD Automation Migration, Rush Analytics API, «Реферат и курсорная», Ansible FreeBSD Replication).
- `GET /api/v1/chats/?page=1` и `/api/v1/chats/list` → `[]`, а `GET /api/v1/chats/all/db` → 60 чатов (там лежат все). `GET /api/v1/chats/list/user/<id>` → чаты конкретного юзера.
- API: `$OPEN_WEBUI_URL` (http://127.0.0.1:20817, проброс через open-terminal), `$OPEN_WEBUI_TOKEN`, `$OPEN_WEBUI_CHAT_ID`, хедер `Authorization: Bearer $OPEN_WEBUI_TOKEN`. curl + python3.12 (модуль sqlite3; CLI sqlite3 может отсутствовать).

## Файлы для восстановления (уже лежат)
`/home/openterminal/workspace/openwebui-restore/`
- `current/webui.db` (336 658 432 б) + `current/webui.db-wal` (36 462 032 б) — копия живой БД (снята 15:00–15:01 18.12)
- `old/webui.db` + `old/webui.db-wal` — копия из ZFS-снапшота `rpool/USERDATA/home_o097v9@2026-12-16-08-39-59` (снята 16.12 08:33–08:39; в снапшоте есть только то, что было до этой даты)
- копии для работы: `/tmp/owui-an/{old,current}__webui.db` (+`-wal`) — открывать `sqlite3.connect("file:...?mode=ro", uri=True)`

## Что уже посчитано (анализ)
- old: `chat` 305, `chat_message` 3757; по юзерам: ighor **255** чатов / 3489 сообщений, danila 20/132, amotoiru 13/76, mbalueva 13/42, sova-spb 4/18. `folder` 0, `user` 7.
- current: `chat` 60, `chat_message` 1326; ighor 10 чатов / 1058 сообщений, остальные как в old.
- **Не хватает 250 чатов ighor (из 255 в old), 3042 сообщения, из них 3 архивных.** Пересечение old∩current = 5 чатов; 5 чатов new (созданы после снапшота).
- Самое новое из потерянного: 15.12 09:38 «Server Storage Audit», 15.12 06:21 «Moodle Password», 14.12 15:22 «Hello World Program»… самое старое — 08–09.04.
- `PRAGMA secure_delete=1` в обеих БД; freelist current 55853 (old 33627) — удалённые страницы обнулены, карвинг JSON-ов чатов из current, скорее всего, бесполезен (нашлись только куски наших же curl-логов с title/ids). Если делать — только как проверка.

## Что сделать
1. Перечитать old-базу, вытащить 250 отсутствующих чатов ighor: из таблиц `chat` (id, title, chat JSON, created_at, updated_at, archived, pinned, meta, folder_id, variables, task_id, current_message_id…) + при необходимости `chat_message` — но лучше через API.
2. **Импорт через API**: `POST {OPEN_WEBUI_URL}/api/v1/chats/import` с телом `{"chats":[{"chat": {...}, "created_at": ..., "updated_at": ..., "folder_id": ..., "pinned": ..., "archived": ..., "meta": {...}, "variables": {...}, "task_id": ..., "current_message_id": ...}]}` (схемы `ChatsImportForm`/`ChatImportForm` — в `/tmp/owui_openapi.json`). Сначала один чат → проверить, что не ломается/не дублируется и сохранились ли id и сообщения; потом батчами все 250; в конце сверить количество (`/api/v1/chats/all/db` / `list/user/f4476a0f-…`) и содержимое выборочно.
3. Откат при проблеме: живая БД — это `current/webui.db` — ничего в ней не менять напрямую; если надо удалить неудачный импорт — через `DELETE /api/v1/chats/{id}`.
4. ПРОВЕРИТЬ, что живые чаты (в т.ч. текущий «Clicker Migration» e3d48a2d-…) и чужие 50 чатов после импорта на месте.

## Ограничения
- Никаких rollback джейла, рестартов Open WebUI, правки DB-файла на диске — работаем с копией в `/tmp/owui-an`, живое — только через API.
- Массовый импорт — только после подтверждения владельца (сначала показать список и отчёт по 1 тестовому чату).
- Секреты (`OPEN_WEBUI_TOKEN`, пароли) в отчёт не писать.
- В отчёте: сколько восстановлено / не восстановлено, что с id/датами/архивностью, ссылки на проверки.
