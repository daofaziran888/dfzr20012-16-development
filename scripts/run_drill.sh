#!/usr/bin/env bash
# 启动后端（独立演练库）并运行模板实例责任预检端到端演练。
# 用法：bash scripts/run_drill.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
OUT="$ROOT/scenario-output"
DB="$BACKEND/runtime/drill_precheck.sqlite3"
PORT="${DRILL_PORT:-8011}"
BASE="http://127.0.0.1:${PORT}"

mkdir -p "$OUT" "$BACKEND/runtime"
rm -f "$DB" "$DB-wal" "$DB-shm"

cd "$BACKEND"
# shellcheck disable=SC2086
WORKBENCH_DB="$DB" PRECHECK_SEAL_SECRET="drill-precheck-seal-2026" \
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PORT" \
  > "$OUT/server.log" 2>&1 &
SRV_PID=$!

cleanup() {
  kill "$SRV_PID" 2>/dev/null || true
  wait "$SRV_PID" 2>/dev/null || true
}
trap cleanup EXIT

echo "等待后端健康检查（$BASE/api/health）..."
ready=0
for _ in $(seq 1 80); do
  if .venv/bin/python -I -c "import urllib.request; urllib.request.urlopen('$BASE/api/health', timeout=1)" 2>/dev/null; then
    ready=1
    break
  fi
  sleep 0.25
done
if [ "$ready" -ne 1 ]; then
  echo "后端未就绪，最近日志："
  tail -50 "$OUT/server.log" || true
  exit 1
fi
echo "后端已就绪，开始演练。"

set +e
.venv/bin/python "$ROOT/scripts/run_template_precheck_drill.py" \
  --base-url "$BASE" --db "$DB" --output-dir "$OUT"
DRILL_RC=$?
set -e

echo "演练退出码：$DRILL_RC"
exit "$DRILL_RC"
