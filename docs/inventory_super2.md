# Инвентаризация super2.office.furgon-center.ru (только чтение, 18.12.2026)

Доступ: `ai@super2.office.furgon-center.ru` (пароль, sshpass) → `sudo -n /bin/sh`.
Ничего не менялось: только чтение (`sysctl`, `zpool/zfs list`, `ifconfig`, `pciconf`-не требовался, `fetch -o /dev/null`).
Все проверки — с этой машины (jail `openterminal`), других хостов не касался.

## 1. Система

| Параметр | Значение |
|---|---|
| hostname | `super2` (FreeBSD 14.3-RELEASE-p8, GENERIC, amd64, `releng/14.3-n271467-2e63e671a93c`) |
| uptime / load | 209 дней 0:30; load 0.00 / 0.02 / 0.00; CPU idle 99% |
| CPU | 2× **Intel Xeon E5-2697 v2 @ 2.70 GHz**, `hw.ncpu = 48` |
| RAM | `hw.physmem` = 412 240 113 664 Б ≈ **384 GiB**; свободно **~288 ГБ** (72 045 396 стр. × 4 КБ); ARC сейчас 73.9 ГБ (`arcstats.c_max` = 411 ГБ, `vfs.zfs.arc_max = 0` — без лимита); wired 75 ГБ |
| Swap | `/dev/stripe/swap` 32 ГБ, занято 0 |
| VT-x | **есть** (`VMX`, `EPT`, `VPID` в `Features2`) |
| vmm | `/boot/kernel/vmm.ko` есть, **не загружен**; при загрузке `hw.vmm.maxcpu = mp_ncpus = 48`; `VM_MAXCPU = MIN(0xfffe, CPU_SETSIZE)` → на VM можно до 48 vCPU |
| bhyve | `/usr/sbin/bhyve` (base 14.3), `bhyvectl`, `bhyveload` — есть |
| vm-bhyve | **не установлен**; в портах (`/usr/ports/sysutils/vm-bhyve`, дерево от 22.04.2026) — **1.7.3** (`NO_BUILD`, только скрипты; опции: `BHYVE_FIRMWARE` → `sysutils/bhyve-firmware`, `GRUB2_BHYVE`, `TMUX`) |
| firmware | порт `sysutils/bhyve-firmware` (UEFI edk2 для bhyve), `sysutils/grub2-bhyve` — есть в дереве |
| pkg | pkg 2.6.2, репо `pkg+https://pkg.FreeBSD.org/FreeBSD:14:amd64/quarterly`; каталог пуст (`/var/db/pkg/repo-FreeBSD` нет), поэтому `pkg search` ругается «wrong OS version»; `meta.conf` репо качается (v2, tzst) → лечится `pkg update -f` |
| Интернет с хоста | `pkg.freebsd.org`, `github.com`, `chromium.googlesource.com`, `cloud-images.ubuntu.com` — **все 200 OK** (напрямую, прокси не нужен) |
| powerd | запущен, частота 2701 МГц (максимум) |

## 2. ZFS

| Пул | Диски | Size | Alloc | Free | Cap | Frag | Health |
|---|---|---|---|---|---|---|---|
| `zfsroot` | raidz1: `gpt/zfsroot0..3` = 4× `ada0..3`, HUA722020ALA330 **2 ТБ SATA HDD 7.2K** | 7.20T | 1.06T | **6.14T** | **14%** | 0% | ONLINE (scrub 13.11.2026, 0 ошибок) |

- Доступно датасетам: **4.34T** (`zfsroot` compression=lz4, atime=off, recordsize=128K, quota/reservation нет).
- Занято: `/home/ighor` **734G** (модели llama), `/tmp` 22G, `ROOT/default` 14.3G, `usr/ports` 10.8G, `usr/src` 5.7G, `home/vbox` 4.3G (там же `Windows10.iso` 4.7G).
- Снапшоты: только мелочь (`usr/src@14.1-RELEASE-p8` 2.98G, `usr/ports@…` 5.5G).
- **Главный тормоз сборки: диск — 4 HDD в raidz1 (не SSD).** Много мелких файлов Chromium будут медленными; имеет смысл virtio-blk на **zvol** (а не файл-образ).

## 3. Сеть (не трогаем)

- `int0` = `bridge0`, **192.168.0.100/24**, gw 192.168.0.1, `inet6 2a00:1370:f100:2::100/80`.
- Члены `int0`: `igb0` (active, 1G full-duplex), `igb1..3` (no carrier), **`tap0..tap9` (все up, carrier нет — свободны)**, `epair10b`.
- `pairs0` = `bridge1` (`epair0a..10a`) — сеть jail'ов, не трогаем.
- DHCP-сервера на хосте **нет**. В LAN по ARP видны только .1 (роутер), .100 (super2), .111, .205.
- **Для bhyve-VM достаточно занять уже существующий свободный `tapN`, включённый в `int0`** — изменения сети хоста не нужны вообще (чисто аддитивно). `tap0..tap5` в конфигах VirtualBox (`/home/vbox/create`, Win10-0..5, bridgeadapter tap$i), поэтому предлагаю `tap6..tap9`.

## 4. Что уже работает на хосте

- `llama-server` (Qwen3.5-4B, порт 80, RSS 4.3 ГБ, `-t 24`), `nfsd`, `ntpd`, `powerd`, `smartd`, `watchdogd`, `sendmail`, `cron`, `sshd`, `inetd`, `vboxnet`.
- `squid` прописан в rc.conf, но **не запущен** (`service -e` его не показывает, в `ps` нет).
- VirtualBox стоит, но `vboxheadless_enable="NO"` — Win10-машины не запущены (в `/home/vbox` только ISO 4.7 ГБ + скрипты).
- Sudo для `ai`: `NOPASSWD: /usr/local/sbin/smartctl -A|-a|-H|-i *, /bin/sh`. Ключей в `/home/ai/.ssh` нет (только пароль).

## 5. Предлагаемые параметры VM

| Параметр | Предложение | Обоснование |
|---|---|---|
| Имя | `camou` (шаблон `ubuntu`/`default`, UEFI) | — |
| ОС | Ubuntu 24.04 LTS cloud image (`noble-server-cloudimg-amd64.img`, ~600 МБ) + cloud-init | доступен (200 OK) |
| Загрузчик | UEFI `bhyve-firmware` (edk2) | штатный путь для cloud image |
| vCPU | **32** (можно 40; максимум 48) | хост 48 потоков; llama-server ест 24 только при запросах; 32 — баланс |
| RAM | **96 GiB** (можно 128) | свободно ~288 ГБ; ARC отдаёт по мере нужды |
| Диск | **400 GiB zvol** (`zfsroot/vm/camou`), virtio-blk, compression=zstd | сборка Chromium ~100–150 ГБ; на пуле 4.34T свободно (cap станет ~20%) |
| Сеть | `tap9` (уже в `int0`) + статический IP `192.168.0.1xx/24`, gw 192.168.0.1, DNS 192.168.0.1 | хост-сеть не меняется |
| Доступ | ssh-ключ ed25519 (сгенерирую на super2), user `ai` с sudo, парольный вход выключен | — |
| Swap в VM | 16 ГБ swapfile | страховка при линковке |

## 6. Изменения на хосте, которые потребуются (все аддитивные)

1. `pkg update -f` + установка `bhyve-firmware` (edk2) и `vm-bhyve` (1.7.3; из pkg или из портов — порт `NO_BUILD`).
2. `kldload vmm` (+ по желанию `sysrc kld_list+=vmm`, чтобы грузился после ребута — ребут не нужен).
3. `zfs create -o compression=zstd -o atime=off zfsroot/vm` (датасет под VM).
4. `/etc/rc.conf`: `vm_enable="YES"`, `vm_dir="zfs:zfsroot/vm"` (+ `vm_list="camou"` — автозапуск, по желанию).
5. (опционально) `sysctl vfs.zfs.arc_max=128G` — чтобы ARC не спорил с VM (сейчас без лимита).
6. Сеть хоста: **ничего не меняется** (берём существующий `tap9`).

## 7. Ожидания по времени

- Установка пакетов/создание VM/cloud-init: ~15–30 мин.
- Клон camouwolf + синк Chromium на пине (десятки ГБ): 1–3 ч (интернет + HDD).
- Холодная сборка Chromium на 32 vCPU / HDD raidz1: **оценка 3–8 ч** (диск — узкое место).
- Тёплая пересборка после правки патча `0003`: 20–60 мин.
