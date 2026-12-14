#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "$SCRIPT_DIR" rev-parse --show-toplevel 2>/dev/null || (cd "$SCRIPT_DIR/../../../.." && pwd))"

usage() {
  cat <<'EOF' >&2
Usage:
  verify-server.sh start  [--state-dir <dir>] [--port <port>]
  verify-server.sh doctor --state-dir <dir>
  verify-server.sh stop   --state-dir <dir>
EOF
  exit 2
}

cmd="${1:-}"
shift || true

STATE_DIR=""
PORT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --state-dir) STATE_DIR="${2:-}"; shift 2 ;;
    --port) PORT="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; usage ;;
  esac
done

pick_free_port() {
  python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()'
}

is_our_pid() {
  local pid="$1"
  kill -0 "$pid" 2>/dev/null || return 1
  ps -p "$pid" -o command= 2>/dev/null | grep -q "lc_checker.web"
}

case "$cmd" in
  start)
    if [[ -z "$STATE_DIR" ]]; then
      STATE_DIR="$(mktemp -d /tmp/verify-lc-checker-server.XXXXXX)"
    else
      mkdir -p "$STATE_DIR"
    fi
    if [[ -z "$PORT" ]]; then
      PORT="$(pick_free_port)"
    fi
    URL="http://127.0.0.1:${PORT}"
    LOG_FILE="${STATE_DIR}/server.log"
    META_FILE="${STATE_DIR}/server.json"
    REV="$(git -C "$REPO_ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"

    PID="$(python3 - "$REPO_ROOT" "$PORT" "$LOG_FILE" <<'PY'
import os, subprocess, sys
cwd, port, log_file = sys.argv[1:]
env = os.environ.copy()
for k in ("AI_GATEWAY_API_KEY", "MCP_ISSUER", "MCP_AUDIENCE", "PUBLIC_URL"):
    env.pop(k, None)
env["LC_HOST"] = "127.0.0.1"
env["PORT"] = port
with open(log_file, "wb") as log:
    p = subprocess.Popen(
        [sys.executable, "-m", "lc_checker.web", port],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        close_fds=True,
    )
print(p.pid)
PY
)"

    python3 - "$META_FILE" "$PID" "$PORT" "$URL" "$REV" "$REPO_ROOT" "$LOG_FILE" <<'PY'
import json, sys
path, pid, port, url, rev, cwd, log = sys.argv[1:]
with open(path, "w") as f:
    json.dump({"pid": int(pid), "port": int(port), "url": url, "rev": rev, "cwd": cwd, "log": log}, f, indent=2)
PY

    ready=0
    for _ in $(seq 1 40); do
      if ! kill -0 "$PID" 2>/dev/null; then
        echo "Server exited prematurely. Log:" >&2
        cat "$LOG_FILE" >&2 || true
        rm -f "$META_FILE"
        exit 1
      fi
      if python3 - "$URL" <<'PY' 2>/dev/null
import json, sys, urllib.request
base = sys.argv[1]
with urllib.request.urlopen(base + "/healthz", timeout=1) as r:
    assert r.status == 200 and json.loads(r.read()).get("ok") is True
with urllib.request.urlopen(base + "/api/sample", timeout=1) as r:
    s = json.loads(r.read())
    assert r.status == 200 and s.get("lc", {}).get("content") and len(s.get("docs", [])) >= 1
with urllib.request.urlopen(base + "/", timeout=1) as r:
    html = r.read().decode("utf-8", "replace")
    assert r.status == 200 and 'id="root"' in html
PY
      then
        ready=1
        break
      fi
      sleep 0.25
    done

    if [[ "$ready" -ne 1 ]]; then
      echo "Server at $URL did not become ready in time. Log:" >&2
      cat "$LOG_FILE" >&2 || true
      if is_our_pid "$PID"; then
        kill "$PID" 2>/dev/null || true
      fi
      rm -f "$META_FILE"
      exit 1
    fi

    python3 - "$META_FILE" "$STATE_DIR" <<'PY'
import json, sys
meta = json.load(open(sys.argv[1]))
meta["state_dir"] = sys.argv[2]
print(json.dumps(meta))
PY
    ;;

  doctor)
    [[ -n "$STATE_DIR" ]] || { echo "--state-dir is required" >&2; usage; }
    META_FILE="${STATE_DIR}/server.json"
    [[ -f "$META_FILE" ]] || { echo "No server metadata at $META_FILE" >&2; exit 1; }

    PID="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["pid"])' "$META_FILE")"
    URL="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["url"])' "$META_FILE")"
    REC_REV="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["rev"])' "$META_FILE")"
    CUR_REV="$(git -C "$REPO_ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"

    if ! is_our_pid "$PID"; then
      echo "Process $PID is not running lc_checker.web" >&2
      exit 1
    fi

    python3 - "$URL" "$PID" "$REC_REV" "$CUR_REV" <<'PY'
import json, sys, urllib.error, urllib.request
base, pid, rec_rev, cur_rev = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]

with urllib.request.urlopen(base + "/healthz", timeout=3) as r:
    health = json.loads(r.read())
    assert r.status == 200 and health.get("ok") is True, f"bad /healthz: {r.status} {health}"

with urllib.request.urlopen(base + "/api/sample", timeout=3) as r:
    sample = json.loads(r.read())
    assert r.status == 200 and sample.get("lc", {}).get("name") and len(sample.get("docs", [])) >= 1, "bad /api/sample"

with urllib.request.urlopen(base + "/", timeout=3) as r:
    html = r.read().decode("utf-8", "replace")
    assert r.status == 200 and 'id="root"' in html, "UI static root not served"

req = urllib.request.Request(base + "/mcp", data=b"{}", method="POST", headers={"Content-Type": "application/json"})
try:
    urllib.request.urlopen(req, timeout=3)
    raise AssertionError("/mcp unexpectedly answered 200 without IdP config")
except urllib.error.HTTPError as e:
    assert e.code == 503, f"/mcp expected 503 fail-closed, got {e.code}"
    mcp_status = e.code

rev_match = (rec_rev == cur_rev)
out = {
    "ok": rev_match,
    "pid": pid,
    "url": base,
    "healthz": health,
    "sample_docs": len(sample["docs"]),
    "ui_served": True,
    "mcp_fail_closed_status": mcp_status,
    "rev_started": rec_rev,
    "rev_current": cur_rev,
    "rev_match": rev_match,
}
print(json.dumps(out))
if not rev_match:
    sys.exit(1)
PY
    ;;

  stop)
    [[ -n "$STATE_DIR" ]] || { echo "--state-dir is required" >&2; usage; }
    META_FILE="${STATE_DIR}/server.json"
    LOG_FILE="${STATE_DIR}/server.log"
    if [[ -f "$META_FILE" ]]; then
      PID="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["pid"])' "$META_FILE")"
      if is_our_pid "$PID"; then
        kill "$PID" 2>/dev/null || true
        for _ in $(seq 1 20); do
          kill -0 "$PID" 2>/dev/null || break
          sleep 0.1
        done
        if is_our_pid "$PID"; then
          kill -9 "$PID" 2>/dev/null || true
        fi
      fi
    fi
    rm -f "$META_FILE" "$LOG_FILE"
    rmdir "$STATE_DIR" 2>/dev/null || true
    echo '{"stopped": true}'
    ;;

  *)
    usage
    ;;
esac
