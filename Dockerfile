FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PATH=/venv/bin:$PATH \
    TZ=Europe/Moscow

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-venv python3-pip \
        ca-certificates curl xz-utils tar gzip bzip2 unzip \
        tini tzdata locales \
        fonts-dejavu-core fonts-liberation fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/* \
    && (sed -i 's/^# *ru_RU.UTF-8/ru_RU.UTF-8/' /etc/locale.gen && locale-gen || true)

# camoucat==0.5.12 brings camoucore==0.8.3, which carries BOTH launchers
# (camoucore.camoucat and camoucore.camouwolf). The separate `camouwolf` wrapper
# package is NOT installed on purpose: camouwolf==0.2.0 pins camoucore==0.8.2
# and forces an old browser build (158.0.8127.36-1) that camoucore 0.8.3 rejects
# (needs >= alpha.1). Without the wrapper, camoucore's own pin (alpha.2) is used.
RUN python3 -m venv /venv \
    && /venv/bin/pip install --no-cache-dir -U pip \
    && /venv/bin/pip install --no-cache-dir "camoucat[geoip]==0.5.12" "camoufox[geoip]==0.5.11"

# system libs for firefox/chromium (playwright's installer knows Ubuntu 24.04 deps)
RUN /venv/bin/playwright install-deps chromium firefox

# download the patched browsers (camoucat = Firefox, camouwolf = Chromium)
RUN /venv/bin/camoucat fetch
RUN /venv/bin/python -m camoucore.camouwolf fetch

# VNC for watching workers (x11vnc + noVNC/websockify) — baked into the image so containers start instantly
RUN apt-get update && apt-get install -y --no-install-recommends x11vnc novnc websockify \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY app/ /app/

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["sleep", "infinity"]
