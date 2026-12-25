#!/usr/bin/env bash
# Run from the repository root on a disposable Linux Docker runner.
set -euo pipefail
umask 077
tmp=$(mktemp -d)
container=""
cleanup() {
    if [[ -n "$container" ]]; then docker rm -fv "$container" >/dev/null; fi
    rm -f -- "$tmp/server.crt" "$tmp/server.key" "$tmp/password"
    rmdir "$tmp"
}
trap cleanup EXIT
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
    -addext subjectAltName=IP:127.0.0.1,DNS:localhost -keyout "$tmp/server.key" -out "$tmp/server.crt" 2>/dev/null
openssl rand -hex 32 > "$tmp/password"
# Only synthetic material. Postgres receives its own read-only key copy in tmpfs.
container=$(docker run -d --mount "type=bind,src=$tmp,dst=/fixture,readonly" \
    --tmpfs /pgtls --publish 127.0.0.1::5432 \
    -e POSTGRES_DB=tg_disposable -e POSTGRES_PASSWORD_FILE=/pgtls/password \
    --entrypoint sh postgres:16-alpine -ec '
        cp /fixture/* /pgtls/
        chown postgres:postgres /pgtls/*
        chmod 600 /pgtls/*
        exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/pgtls/server.crt -c ssl_key_file=/pgtls/server.key
    ')
for i in {1..60}; do
    if docker exec "$container" pg_isready -h 127.0.0.1 -U postgres -d tg_disposable >/dev/null; then break; fi
    sleep 1
done
docker exec "$container" pg_isready -h 127.0.0.1 -U postgres -d tg_disposable
endpoint=$(docker port "$container" 5432/tcp)
[[ "$endpoint" =~ ^127\.0\.0\.1:([0-9]+)$ ]]
STAGE_PORT="${BASH_REMATCH[1]}" STAGE_CA="$tmp/server.crt" STAGE_PASSWORD="$(cat "$tmp/password")" \
    python tls_smoke.py --postgres
