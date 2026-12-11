#!/usr/bin/env bash
# Reproduce the Breakerwatch supervised-stop acceptance ledger from a clean
# journal. Runs the regression suite, preserves the README demo and the
# independent operator drill commands, then runs the full replay entry and
# verifies the decisive facts through real CLI processes and HTTP read-back.
#
# Usage: scripts/reproduce.sh [port]
#   port  HTTP reader port for the replay ledger (default 22651)
# Requires Python 3.11 and the standard library only; curl is used for the
# README reader smoke checks.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT/src"
export PYTHONDONTWRITEBYTECODE=1
PY="${PYTHON:-python3}"
REPLAY_PORT="${1:-22651}"
TUTORIAL_PORT=22650
STATE_DIR="$ROOT/state"
REPLAY_DB="$STATE_DIR/replay.sqlite"
TUTORIAL_DB="$STATE_DIR/tutorial.sqlite"
SHIFT_DB="$STATE_DIR/shift.sqlite"
WITNESS_FILE="$STATE_DIR/witness-ffpp.json"
REPLAY_REPORT="$STATE_DIR/replay-report.json"

mkdir -p "$STATE_DIR"

wait_health() {
  local url="$1" tries=0
  while ! curl -fsS "$url" >/dev/null 2>&1; do
    tries=$((tries + 1))
    if [[ "$tries" -gt 60 ]]; then
      echo "reader did not become ready: $url" >&2
      return 1
    fi
    sleep 0.1
  done
}

start_reader() {
  local db="$1" port="$2" log="$3" pid
  "$PY" -m breakerwatch --db "$db" serve --host 127.0.0.1 --port "$port" >"$log" 2>&1 &
  pid=$!
  wait_health "http://127.0.0.1:$port/healthz"
  echo "$pid"
}

stop_reader() {
  local pid="$1"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  fi
}

echo "== [1/6] regression suite (unittest discover) =="
"$PY" -m unittest discover -s tests -p 'test_*.py'

echo "== [2/6] README quick-start rehearsals on :memory: =="
"$PY" -m breakerwatch --db :memory: demo >/dev/null
"$PY" -m breakerwatch --db :memory: bench --rows 128 --runs 12 >/dev/null
"$PY" -m breakerwatch --db :memory: fuzz --cases 80 >/dev/null
echo "demo / bench / fuzz OK"

echo "== [3/6] preserved README independent-operator drill (clean $SHIFT_DB) =="
rm -f "$SHIFT_DB" "$SHIFT_DB-wal" "$SHIFT_DB-shm"
# These are exactly the commands documented in examples/README.md.
"$PY" -m breakerwatch register examples/line.json
"$PY" -m breakerwatch open wing examples/profile.json
"$PY" -m breakerwatch submit wing evening examples/reviews.json
"$PY" -m breakerwatch report wing evening
"$PY" -m breakerwatch start wing examples/request.json
"$PY" -m breakerwatch compute wing sample-request
"$PY" -m breakerwatch collect wing sample-request
"$PY" -m breakerwatch order wing examples/exercise.json
"$PY" -m breakerwatch adopt wing drill
"$PY" -m breakerwatch rack wing
"$PY" -m breakerwatch job wing sample-request

echo "== [4/6] clean-ledger acceptance replay ($REPLAY_DB) =="
rm -f "$REPLAY_DB" "$REPLAY_DB-wal" "$REPLAY_DB-shm" "$REPLAY_REPORT" "$WITNESS_FILE"
"$PY" -m breakerwatch --db "$REPLAY_DB" replay >"$REPLAY_REPORT"
"$PY" - <<'PY'
import json
from pathlib import Path
report = json.loads(Path('state/replay-report.json').read_text())
assert report['ok'] is True, [c for c in report['checks'] if not c['passed']]
first = report['first_evidence']
Path('state/witness-ffpp.json').write_text(json.dumps(
    {'witness': first['witness_id'], 'trigger': first['crossing_position']}, sort_keys=True))
print(f"replay OK: {len(report['checks'])} checks; first crossing position "
      f"{first['crossing_position']} at {first['crossing_units']}; witness "
      f"{first['witness_id'][:16]}...; support counts {first['support_counts']}")
PY

echo "== [5/6] real fresh CLI processes re-read witness, rack, receipts and jobs =="
"$PY" -m breakerwatch --db "$REPLAY_DB" report watch ffpp
"$PY" -m breakerwatch --db "$REPLAY_DB" verify-witness watch ffpp "$WITNESS_FILE"
# Cross-process retries of the actual issuance and adoption read the same
# immutable order and keep the newer active generation.
"$PY" -m breakerwatch --db "$REPLAY_DB" hold watch ffpp stop-ffpp
"$PY" -m breakerwatch --db "$REPLAY_DB" adopt watch stop-ffpp
"$PY" -m breakerwatch --db "$REPLAY_DB" report watch fpfp
"$PY" -m breakerwatch --db "$REPLAY_DB" compare watch ffpp fpfp
"$PY" -m breakerwatch --db "$REPLAY_DB" rack watch
"$PY" -m breakerwatch --db "$REPLAY_DB" receipt watch stop-ffpp
"$PY" -m breakerwatch --db "$REPLAY_DB" job watch early-live
"$PY" -m breakerwatch --db "$REPLAY_DB" job watch late-live
"$PY" -m breakerwatch --db "$REPLAY_DB" job harbor harbor-pair
"$PY" -m breakerwatch --db "$REPLAY_DB" job jetty jetty-pair
"$PY" -m breakerwatch --db "$REPLAY_DB" job jetty jetty-pair-redo
"$PY" -m breakerwatch --db "$REPLAY_DB" authorities watch
"$PY" -m breakerwatch --db "$REPLAY_DB" audit watch

echo "== [6/6] HTTP reader read-back checks on port $REPLAY_PORT =="
REPLAY_PID=""
TUTORIAL_PID=""
cleanup() {
  stop_reader "$REPLAY_PID"
  stop_reader "$TUTORIAL_PID"
}
trap cleanup EXIT
REPLAY_PID="$(start_reader "$REPLAY_DB" "$REPLAY_PORT" "$STATE_DIR/replay-serve.log")"
"$PY" scripts/http_readback_check.py "http://127.0.0.1:$REPLAY_PORT"
curl -fsS "http://127.0.0.1:$REPLAY_PORT/risk/watch/ffpp" | "$PY" -c 'import json,sys; d=json.load(sys.stdin); print("HTTP /risk/watch/ffpp ->", d["status"], "trigger", d["trigger"], d["terminal_units"])'
curl -fsS "http://127.0.0.1:$REPLAY_PORT/result/jetty/jetty-pair" | "$PY" -c 'import json,sys; d=json.load(sys.stdin); print("HTTP /result/jetty/jetty-pair ->", d["state"], d["withdrawal"]["reason"])'
stop_reader "$REPLAY_PID"
REPLAY_PID=""

echo "== bonus: README reader flow with state/tutorial.sqlite on port $TUTORIAL_PORT =="
rm -f "$TUTORIAL_DB" "$TUTORIAL_DB-wal" "$TUTORIAL_DB-shm"
"$PY" -m breakerwatch --db "$TUTORIAL_DB" demo >/dev/null
TUTORIAL_PID="$(start_reader "$TUTORIAL_DB" "$TUTORIAL_PORT" "$STATE_DIR/tutorial-serve.log")"
curl -fsS "http://127.0.0.1:$TUTORIAL_PORT/healthz"
echo
curl -fsS "http://127.0.0.1:$TUTORIAL_PORT/result/wing/warmup" | "$PY" -c 'import json,sys; d=json.load(sys.stdin); print("README /result/wing/warmup ->", d["state"], d["delivery"]["outputs"][0]["role"])'
curl -fsS "http://127.0.0.1:$TUTORIAL_PORT/risk/wing/evening" | "$PY" -c 'import json,sys; d=json.load(sys.stdin); print("README /risk/wing/evening ->", d["status"], d["terminal_units"])'
curl -fsS "http://127.0.0.1:$TUTORIAL_PORT/rack/wing" | "$PY" -c 'import json,sys; d=json.load(sys.stdin); print("README /rack/wing -> generation", d["generation"], d["seat_counts"])'
stop_reader "$TUTORIAL_PID"
TUTORIAL_PID=""
trap - EXIT

echo
echo "ALL REPRODUCTION CHECKS PASSED"
echo "Evidence ledger: $REPLAY_DB"
echo "Replay report:   $REPLAY_REPORT"
