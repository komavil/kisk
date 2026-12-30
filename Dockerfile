# kisk — inventaire des disques USB / cartes SD (API FastAPI + SPA). Image non-root, données dans /data.
# images de base épinglées par empreinte (tag@sha256) ; Dependabot (.github/dependabot.yml) propose les mises à jour
FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
ARG VERSION=dev
LABEL org.opencontainers.image.title="kisk" \
      org.opencontainers.image.description="Catalogue of USB drives and SD cards with printable labels" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.source="https://github.com/komavil/kisk" \
      org.opencontainers.image.vendor="Gregory Roche"

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 TZ=Europe/Paris \
    KISK_DATA=/data KISK_SCANNER_DIR=/app/scanner

WORKDIR /app
# libnfs : destination NFS des sauvegardes de l'application, sans montage ni droit root
RUN apt-get update && apt-get install -y --no-install-recommends libnfs14 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt
COPY backend/app/ /app/app/
COPY scanner/ /app/scanner/

# console d'administration : docker exec kisk kisk-ctl enroll-code | reset-admin | version
RUN printf '#!/bin/sh\ncd /app && exec python -m app.ctl "$@"\n' > /usr/local/bin/kisk-ctl \
 && chmod 755 /usr/local/bin/kisk-ctl
RUN groupadd -g 1000 kisk && useradd -u 1000 -g 1000 -M -d /tmp -s /usr/sbin/nologin kisk \
 && mkdir -p /data && chown 1000:1000 /data
USER 1000:1000

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/v1/health', timeout=4)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1", "--no-server-header", "--proxy-headers", "--forwarded-allow-ips", "*", "--timeout-graceful-shutdown", "5"]
