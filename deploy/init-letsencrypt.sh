#!/usr/bin/env bash
# First-time TLS bootstrap: start Nginx with a throwaway self-signed cert, obtain the real
# Let's Encrypt certificate via the webroot challenge, then reload Nginx.
# Usage (repo root):  DOMAIN=api.example.com EMAIL=ops@example.com deploy/init-letsencrypt.sh
set -euo pipefail
: "${DOMAIN:?set DOMAIN}"
: "${EMAIL:?set EMAIL}"
COMPOSE="docker compose -f deploy/docker-compose.yml --env-file .env"
LIVE="/etc/letsencrypt/live/${DOMAIN}"

echo "==> Creating temporary certificate"
docker volume create vpn_certs >/dev/null
docker run --rm -v vpn_certs:/etc/letsencrypt alpine:3 sh -c "apk add --no-cache openssl >/dev/null && mkdir -p ${LIVE} && \
  openssl req -x509 -nodes -newkey rsa:2048 -days 1 -subj /CN=localhost \
  -keyout ${LIVE}/privkey.pem -out ${LIVE}/fullchain.pem"

echo "==> Starting nginx"
$COMPOSE up -d nginx

echo "==> Removing temporary certificate"
$COMPOSE run --rm --entrypoint sh certbot -c "rm -rf /etc/letsencrypt/live/${DOMAIN} \
  /etc/letsencrypt/archive/${DOMAIN} /etc/letsencrypt/renewal/${DOMAIN}.conf"

echo "==> Requesting Let's Encrypt certificate"
$COMPOSE run --rm --entrypoint certbot certbot certonly --webroot -w /var/www/certbot \
  -d "${DOMAIN}" --email "${EMAIL}" --agree-tos --no-eff-email --rsa-key-size 4096

$COMPOSE exec nginx nginx -s reload
echo "==> Done. Certificates renew automatically (certbot service)."
