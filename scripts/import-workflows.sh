#!/usr/bin/env bash
# Import the committed workflow JSON into the running n8n instance, then
# restart it so the active workflow's webhook is registered.
set -euo pipefail

COMPOSE="${COMPOSE:-docker compose}"

echo "Waiting for n8n to come up..."
for _ in $(seq 1 90); do
  if curl -fsS http://localhost:5678/healthz >/dev/null 2>&1; then break; fi
  sleep 2
done

if ! curl -fsS http://localhost:5678/healthz >/dev/null 2>&1; then
  echo "n8n did not become healthy. Check: $COMPOSE logs n8n" >&2
  exit 1
fi

echo "Importing workflows..."
$COMPOSE exec -T n8n n8n import:workflow --separate --input=/workflows

# n8n deactivates workflows on import as a safety measure, so the webhook is
# not registered yet. Activate the router explicitly, then restart.
echo "Activating the record router..."
$COMPOSE exec -T n8n n8n update:workflow --id=recordrouter001 --active=true

echo "Restarting n8n so the webhook is registered..."
$COMPOSE restart n8n >/dev/null

for _ in $(seq 1 60); do
  if curl -fsS http://localhost:5678/healthz >/dev/null 2>&1; then break; fi
  sleep 2
done

echo
$COMPOSE exec -T n8n n8n list:workflow || true
echo
echo "Done."
echo "  n8n editor   http://localhost:5678"
echo "  live view    http://localhost:8080"
echo "  inbox        http://localhost:8025"
