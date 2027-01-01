#!/usr/bin/env bash
# kisk — installation / mise à jour sur un hôte Docker (Compose v2). Usage : ./installer.sh [--source] [url-publique]
# Crée .env (depuis .env.exemple) s'il n'existe pas : KISK_URL (argument, sinon http://<IP de l'hôte>:<port>) et
# KISK_TOKEN (jeton aléatoire des scanners). Tire l'image ghcr.io/komavil/kisk (ou la construit depuis ce
# dépôt avec --source), démarre la stack et attend le healthcheck (docker compose up --wait), puis affiche l'URL, le
# jeton des scanners et, au premier démarrage, le code de premier accès de l'assistant. Relancé plus tard, il met à jour.
set -euo pipefail
cd "$(dirname "$0")"
FICHIERS=(-f docker-compose.yml)
if [ "${1:-}" = "--source" ]; then FICHIERS+=(-f docker-compose.source.yml); shift; fi
command -v docker >/dev/null || { echo "Docker est requis (https://docs.docker.com/engine/install/)" >&2; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "Docker Compose v2 est requis (docker compose)" >&2; exit 1; }
if [ ! -f .env ]; then
  cp .env.exemple .env
  chmod 600 .env
  port="$(sed -n 's/^KISK_PORT_HTTP=//p' .env)"
  ip="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<NF;i++) if($i=="src") print $(i+1)}')"
  url="${1:-http://${ip:-localhost}:${port:-8099}}"
  jeton="$(od -An -tx1 -N32 /dev/urandom | tr -d ' \n')"
  sed -i "s|^KISK_URL=.*|KISK_URL=${url}|; s|^KISK_TOKEN=.*|KISK_TOKEN=${jeton}|" .env
  echo ".env créé (adresse publique : ${url})"
elif [ -n "${1:-}" ]; then
  sed -i "s|^KISK_URL=.*|KISK_URL=$1|" .env
fi
set -a; . ./.env; set +a
[ -n "${KISK_TOKEN:-}" ] || { echo "KISK_TOKEN vide dans .env" >&2; exit 1; }
if [ ${#FICHIERS[@]} -gt 2 ]; then
  docker compose "${FICHIERS[@]}" build
else
  docker compose "${FICHIERS[@]}" pull
fi
docker compose "${FICHIERS[@]}" up -d --wait --wait-timeout 90 || { docker compose "${FICHIERS[@]}" logs --tail 30 kisk; exit 1; }
echo "Interface : ${KISK_URL}"
echo "Jeton des scanners (KISK_TOKEN, dans .env) : ${KISK_TOKEN}"
code="$(docker exec kisk cat /data/secrets/enroll-code 2>/dev/null || true)"
if [ -n "$code" ]; then
  echo "Premier démarrage — code de premier accès : ${code}"
  echo "(à saisir dans l'assistant de la page d'accueil : compte administrateur local, TOTP facultatif, accès centralisé)"
  echo "Code perdu : docker exec kisk kisk-ctl enroll-code"
fi
