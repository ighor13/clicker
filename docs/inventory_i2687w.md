# Инвентаризация i2687w.home.home.ighor.ru (только чтение, 16.12.2026)

Доступ: `ai@i2687w.home.home.ighor.ru` → `sudo -n /bin/sh` (sudoers-правило с `/bin/sh`, root без пароля).
Ничего не изменялось: только чтение (sysctl, zpool/zfs list, ifconfig, netstat, конфиги, nc/host).

## 1. Система

| Параметр | Значение |
|----------|----------|
| hostname | i2687w (DNS: `i2687w.home.home.ighor.ru` = 192.168.80.1) |
| OS | FreeBSD 14.1-RELEASE-p8 (`releng/14.1-n267741-f389e68ca980`) **CUSTOM** amd64 (kernel и world одинаково) |
| Uptime | 47 дней 23:25 |
| Load average | 0.01 / 0.06 / 0.03 — простаивает |
| CPU | Intel Xeon E5-2687W 0 @ 3.10GHz, **hw.ncpu = 32** (логических) |
| RAM | hw.physmem = 206 064 582 656 B ≈ **192 GiB** |
| VT-x | **есть** (`VMX` в dmesg.boot) |
| vmm | модуль есть (`/boot/kernel/vmm.ko`, 512 КБ), **не загружен** (нет в loader.conf/kld_list), `hw.vmm.*` не настроены |

Занятость памяти сейчас: `v_wire_count` = 46.3M страниц из 49.0M — почти вся память в «wired» = ZFS ARC (vfs.zfs.arc_max = 0, т.е. без лимита). Свободных ~9.5 ГБ. При старте VM на 48–64 ГБ ARC будет вытесняться; имеет смысл задать `vfs.zfs.arc_max` (например 96 ГБ), чтобы оставить детерминированный запас (обсудить).

## 2. ZFS

| Пул | Диски / топология | Size | Alloc | Free | Cap | Frag | Health |
|-----|-------------------|------|-------|------|-----|------|--------|
| zroot | raidz1-0: ada0p3, ada2p3, ada1p3 | 2.70T | 1.99T | 732G | **73%** | 51% | ONLINE |
| zbackup | raidz1-0: gpt/zbackup0..5 (6 дисков) | 21.8T | 18.1T | 3.72T | **82%** | 36% | ONLINE |

Датасеты `zroot` (17 шт.): `zroot/ROOT/default` (12.3G, lz4, `/`), `zroot/home` (1.30T, gzip-1), `zroot/home/vbox` (1.30T used / 663G refer, gzip-1), `zroot/usr`, `zroot/var/*`, `zroot/tmp` — всё lz4/gzip; **zstd нигде нет**.
`zbackup` смонтирован в `/home/backup` (14.5T, zstd-9).

Важно: **доступно для новых датасетов на zroot — около 430 ГБ** (df/zfs avail 430G; zpool free 732G — расхождение из-за 51% фрагментации и учёта; ориентироваться на 430G).

Снапшоты на zroot — существенные:
- `zroot/home/vbox@clear` — **433G** (нояб. 2025)
- `zroot/home/vbox@2026-02-16-12-09-41` — **215G**
- прочие — мелочь (zroot/usr/src@14.0-RELEASE 2.54G, ports 170M).
Итого на снапшотах ~650 ГБ в vbox-датасете. VirtualBox не трогаем (решение владельца), но **если бы эти снапшоты удалить — освободилось бы ~650 ГБ**, сразу стало бы 430+650 ≈ 1 ТБ на zroot. Только с вашей санкции.

Прочее: `vfs.zfs.min_auto_ashift=12` (sysctl.conf); `zroot` не имеет quota/reservation; `zroot/home/vbox` compression gzip-1.

## 3. Сеть

- **ext0** (renamed re0): uplink, 192.168.8.2/24 по DHCP (`SYNCDHCP`, шлюз 192.168.8.1), 1000baseT full-duplex. Это «внешний» интерфейс (pf NAT + altq-очереди).
- **igb0..igb3** (4 порта 1G): подняты, PROMISC, **в составе моста int0** (без IP).
- **int0** = bridge0 (переименован): `inet 192.168.80.1 netmask 255.255.255.0`, `inet6 2a00:1370:f100:2:80::1/80`;
  участники: igb0-3 + tap0..tap19 (20 tap-устройств — под будущие Win10 VBox-машины; сейчас `no carrier`).
- **dhcpd** работает на int0: subnet 192.168.80.0/24, range .3–.250, routers 192.168.80.1, DNS 192.168.80.2 + 192.168.37.1, domain `home.home.ighor.ru`, range НЕ authoritative.
- **tun0** — OpenVPN (172.16.0.66→172.16.0.65, v6 2a00:1370:f100:2:dead::80): host имеет маршруты через VPN ко **всем** 192.168.x.0/24 (0-5, 10-12, 20-21, 37-41, 45-52, 60-62, 70, 81-84, 90-94, 100-105, 110, 150, 200-203) — т.е. **и home-сети (`home.home.ighor.ru`), и office-сети доступны через хост**.
- **DNS**: 192.168.80.2, 2a00:1370:f100:2:80::777, 192.168.8.1; search `home.home.ighor.ru`; резолвятся: `orangepi0.home.home.ighor.ru → 192.168.50.3`, `orangepi-r1 → 192.168.82.1`, `proxy-0 → 192.168.37.95`, `slavik → 192.168.41.1`, `raspberry1 → алиас rpi1`, `tech6-0.office.furgon-center.ru → 192.168.5.27`, `squid.office.furgon-center.ru → 192.168.4.101`.
- **Доступность прокси**: с хоста TCP/3128 открыт у `orangepi0`, `tech6-0`, `squid.office` (nc -z ok).
- **pf** (`/etc/pf.conf`): nat on ext0 (RFC1918 → ext0), block in on ext0 извне (кроме established), block RFC1918 → ext0, altq на ext0 (priq: ssh/sip/vpn/std), `pass on tun0 inet6`. Явных правил на int0 нет.

### Как получить DHCP-адрес для VM
Единственная работающая DHCP-раздача с настройками — **на int0 (192.168.80.0/24)**: наш dhcpd выдаёт адрес `.3–.250`, шлюз = хост (192.168.80.1), DNS = 192.168.80.2 / 192.168.37.1. В этой сети хост сам маршрутизирует весь трафик (в интернет через ext0+NAT, к home/office Squid-нодам через OpenVPN tun0). Это точь-в-точь схема, по которой работают Win10-VM в VBox.
**Вывод: bhyve-VM надо вешать в существующий мост int0** (tap VM → int0), а не в ext0/192.168.8.x: за ext0 сидит домашний роутер, и он не знает про наши VPN-маршруты к 192.168.50.x/5.x/4.x/37.x, так что прокси-ноды из «LAN»-сегмента 192.168.8.0/24 были бы недоступны. При бридже в int0 «всё отдастся само» — как вы и сказали.

## 4. Установленное ПО (302 пакета, релевантное)

| Пакет | Примечание |
|-------|------------|
| squid-6.12_1 | **работает**, `http_port 3128`, allow localnet 192.168.0.0/16, `forwarded_for delete`; слушает `*:3128` |
| virtualbox-ose-6.1.50_8 + kmod | установлен; **не запущен** (vboxheadless_enable=NO, 20 машин serv0..serv19 Win10-0..19 прописаны, пользователь vbox) |
| smartmontools-7.4_2 | |
| python311-3.11.11 + py311-* | есть системный Python 3.11 (не 3.12), различных py311-пакетов много |
| **vm-bhyve / edk2-bhyve / grub2-bhyve** | **НЕТ** (не установлены, в кэше pkg нет) |

`/usr/local/etc/vm-bhyve`, `/usr/local/vm`, `/var/db/vm-bhyve` — отсутствуют (чистая система под bhyve).

## 5. Сервисы (rc.conf)

`sshd`, `ntpd`, `inetd`, `smartd`, `zfs`, `powerdxx`, `pf` + `pflog`, `dhcpd` + `dhcpd6`, `radvd`, `rtsold`, `openvpn`, `nfs_server` + `nfs_client` + `mountd` + `rpcbind`, `watchdogd`, **`squid`**, `vboxnet_enable=YES` (vboxheadless выключен), `gateway_enable=YES`, `ipv6_gateway_enable=YES`.
cloned_interfaces: bridge0 + tap0..tap19. `ifconfig_bridge0_name=int0`, `ifconfig_re0_name=ext0`.

## 6. Что понадобится сделать (на согласование)

1. **Пакеты**: `pkg install vm-bhyve edk2-bhyve grub2-bhyve` (+ `qemu-tools` — если понадобится cloud-init seed ISO; впрочем cloud-init умеется и без него — см. ниже).
2. **vmm**: `kldload vmm` (или `sysrc kld_list+=vmm`, без перезагрузки); проверить/поднять `hw.vmm.maxcpu` (если дефолт < 20 — а дефолт на FreeBSD vmm как раз ограничивает число vCPU; проверим после загрузки модуля) и `hw.vmm.create_limit` (1 VM).
3. **ZFS**: датасет `zroot/vm` c `compression=zstd`, `atime=off` (в `vm-bhyve` как `vm_dir=zfs:zroot/vm`). Свободно 430 ГБ → диск VM **200 ГБ** (безопасно: cap 73% → ~80%); 300 ГБ — впритык (~85%); 400 ГБ — не влезет по-хорошему. Альтернатива: удалить старый снапшот `zroot/home/vbox@clear` (433G) — **только с вашей санкции**, VBox не трогаем, но снапшот к нему и не относится; тогда на диске VM можно смело 400 ГБ.
4. **Сеть**: tap VM → **int0** (существующий мост), адрес по DHCP из 192.168.80.3–.250; шлюз/DNS от нашего dhcpd; дальше трафик к прокси-нодам идёт через хост (tun0).
5. **VM**: Ubuntu 24.04 cloud image (UEFI/edk2-bhyve), cloud-init: user `ai`? (или `clicker`) + ssh-ключ + docker. CPU/RAM по вашему выбору (рекомендую 16 vCPU / 48 GiB или 20 / 64 GiB).
   - при 64 ГиБ — **настоятельно** задать `vfs.zfs.arc_max=96G` (иначе ARC будет вытесняться и бороться за память с VM; 192 − 64 − ~24 = ~104 ГБ, округляем вниз).
   - при 48 ГиБ — ARC можно не лимитировать, но лучше всё равно поставить (например 128G).
6. **Перезагрузка** хоста не требуется (vmm — модуль, грузится на ходу); но для живучести после ребута добавим в `loader.conf`/`kld_list` + `vm_enable=YES`.
7. **Автозапуск**: `vm_enable=YES`, `vm_dir=zfs:zroot/vm`, `vm_startup` (или `vm startup`).

## 7. Открытые вопросы

1. Диск VM: 200 ГБ (без изменений на zroot) или чистим `zroot/home/vbox@clear` (433 ГБ, снапшот VBox-датасета) и делаем 400 ГБ? Снапшот не трогал.
2. RAM VM: 48 или 64 ГиБ (и, соответственно, ставлю ли `vfs.zfs.arc_max`)?
3. vCPU: 16 или 20?
4. Учитывая, что int0 — рабочая сеть VBox-фермы (igb0-3 + tap0-19): нормально, что bhyve-VM будет в том же 192.168.80.0/24 (адрес даст наш dhcpd)? (рекомендую именно так — иначе не будет маршрутов к прокси-нодам)
5. Ubuntu: 24.04 LTS; имя VM (`clicker`?), имя пользователя в VM, ваш публичный SSH-ключ для доступа (или пароль?).
6. Ставить ли в VM Docker сразу (или сначала «голую» Ubuntu, а docker отдельным шагом)?
7. Разрешение на `pkg install` и правку `loader.conf`/`rc.conf` — уже сейчас или ждём явного «го»?

## 8. Ограничения/замечания

- Ядро **CUSTOM** — нестандартная сборка; vmm.ko лежит в `/boot/kernel/` и соответствует ядру, но при kldload проверим на отсутствие несовместимости (если не загрузится — вариант `sysrc kld_list+=vmm` + перезагрузка, последнее — только с вашим согласием).
- В системе параллельно висит VBox-модуль (`vboxdrv.ko` загружен). Если в будущем VBox-VM включат одновременно с bhyve, они подерутся за VT-x — сейчас vboxheadless выключен, конфликта нет (не трогаем).
- На хосте уже работает **Squid 3128** (для VBox-фермы). Он принимает `localnet` (включая 192.168.80.0/24), но для нашей схемы не используется: воркеры идут прямо на Squid-ноды из `proxies` (по вашему решению 16.12).
- Legacy Python на хосте 3.11; наша рабочая среда будет в VM (Python 3.12 + Docker) — хостовый python не требуется.
