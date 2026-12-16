set -euo pipefail
directory=/home/plane/crm-one-way-sync-20261216
umask 077
exec 9>"$directory/run.lock"
flock -n 9 || exit 0
name=crm-one-way-sync-run-20261216
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT
docker create --name "$name" --network plane-test_private --memory 512m --cpus 0.5 --no-healthcheck \
  -v "$directory:/state" -v "$directory:/sync:ro" -e CRM_SYNC_CONFIG=/state/config.json \
  --entrypoint python company-crm-api:performance-20261216-port2026 /sync/sync.py >/dev/null
docker network connect plane-production_default "$name"
docker start -a "$name"
test "$(docker inspect "$name" --format '{{.State.ExitCode}}')" = 0
