#!/usr/bin/env bash
set -euo pipefail

REPO="${COMPONENT_DSH_METHOD_ROOT:?COMPONENT_DSH_METHOD_ROOT is required}"
cd "$REPO"

# Runtime-only secrets: never bake .env into the image.
if [ -f "$REPO/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$REPO/.env"
  set +a
fi

export OPENAI_BASE_URL="${OPENAI_BASE_URL:-${OPENAI_API_BASE:-http://127.0.0.1:1/v1}}"
export COMPONENT_DSH_MODEL="${COMPONENT_DSH_MODEL:-${MODEL_NAME:-dummy}}"
export AGENT_BACKEND="${AGENT_BACKEND:-dsh}"

export PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
export COMPONENT_WORKSPACES_ROOT="${COMPONENT_WORKSPACES_ROOT:-$(dirname "$REPO")/workspaces}"
export DSH_HOME="${DSH_HOME:-$(dirname "$REPO")/.dsh-home}"
export DSH_TELEMETRY_MODE=DISABLED
export COMPONENT_METHOD_RUN_ROOT="${COMPONENT_METHOD_RUN_ROOT:-$COMPONENT_WORKSPACES_ROOT/default/.agent}"
export COMPONENT_DSH_METHOD_ROOT="$REPO"
export COMPONENT_DSH_PYTHON_BIN="${COMPONENT_DSH_PYTHON_BIN:-/usr/local/bin/python}"
export COMPONENT_DSH_NODE_BIN="${COMPONENT_DSH_NODE_BIN:-/opt/node24/bin/node}"
export PATH="$(dirname "$COMPONENT_DSH_NODE_BIN"):$PATH"

export HOME="${HOME:-$DSH_HOME/_container_home}"
export XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$HOME/.cache}"
export TMPDIR="${TMPDIR:-/tmp}"
mkdir -p "$HOME" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" \
         "$COMPONENT_METHOD_RUN_ROOT" "$DSH_HOME"

# The foreground terminal needs neither a Web bind address nor a browser.
if [[ "${1:-}" == --cli ]]; then
  exec "$REPO/tools/start_dsh_console.sh" --cli --dsh-home "$DSH_HOME"
fi

# DSH rejects wildcard --host values. Bind one concrete container interface.
HOST_IP="${DSH_WEB_HOST:-}"
if [ -z "$HOST_IP" ]; then
  HOST_IP="$(node -e '
    const os = require("os");
    for (const rows of Object.values(os.networkInterfaces())) {
      for (const row of rows || []) {
        if (row.family === "IPv4" && !row.internal) {
          console.log(row.address);
          process.exit(0);
        }
      }
    }
    process.exit(1);
  ')"
fi
if [ -z "$HOST_IP" ]; then
  echo "ERROR: no non-internal IPv4 interface found; set DSH_WEB_HOST" >&2
  exit 2
fi

PORT="${DSH_WEB_PORT:-3080}"
PUBLIC_URL="${DSH_PUBLIC_URL:-http://localhost:${PORT}}"

if [ ! -x "$REPO/dsh/node_modules/.bin/dsh" ]; then
  echo "ERROR: $REPO/dsh/node_modules/.bin/dsh is missing." >&2
  echo "Run: ./tools/docker_bootstrap.sh" >&2
  exit 2
fi

exec "$REPO/tools/start_dsh_console.sh" \
  --host "$HOST_IP" \
  --port "$PORT" \
  --dsh-home "$DSH_HOME"
