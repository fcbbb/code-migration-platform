#!/usr/bin/env bash
# Start the DSH Web console or terminal chat for the Component Method pipeline.
#
#   ./tools/start_dsh_console.sh --cli    # interactive terminal, no Web server
#   ./tools/start_dsh_console.sh
#   ./tools/start_dsh_console.sh --check  # sync dependencies and check runtime only
#   ./tools/start_dsh_console.sh --port 8080 --open
#   ./tools/start_dsh_console.sh --workspaces-root /path/to/workspaces
#
# It prepares a disposable DSH_HOME profile from the official `web` template,
# links this repository's DSH plugins, and boots `dsh web` with the
# `component-method-web` profile.  Open the printed token URL in a browser.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd -P)"
cd "$REPO"

PORT="${DSH_WEB_PORT:-3080}"
HOST="${DSH_WEB_HOST:-127.0.0.1}"
CLI=0
OPEN=0
CHECK=0
WORKSPACES=""
RUN_ROOT=""

while [ $# -gt 0 ]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --host) HOST="$2"; shift 2 ;;
    --cli) CLI=1; shift ;;
    --open) OPEN=1; shift ;;
    --check) CHECK=1; shift ;;
    --dsh-home) DSH_HOME="$2"; shift 2 ;;
    --workspaces-root) WORKSPACES="$2"; shift 2 ;;
    --run-root) RUN_ROOT="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,9p' "$0"
      exit 0
      ;;
    *)
      echo "unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [ -f "$REPO/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$REPO/.env"
  set +a
fi

export COMPONENT_WORKSPACES_ROOT="${WORKSPACES:-${COMPONENT_WORKSPACES_ROOT:-$(dirname "$REPO")/workspaces}}"
DSH_HOME="${DSH_HOME:-$(dirname "$REPO")/.dsh-home}"
RUN_ROOT="${RUN_ROOT:-${COMPONENT_METHOD_RUN_ROOT:-$COMPONENT_WORKSPACES_ROOT/default/.agent}}"
if ! command -v uv >/dev/null 2>&1; then
  echo "ERROR: install uv first (macOS: brew install uv)" >&2
  exit 2
fi
export UV_PROJECT_ENVIRONMENT="${CM_WEB_VENV:-$REPO/.venv}"
unset VIRTUAL_ENV PYTHONHOME
if [ "${CM_PREBUILT_VENV:-0}" != 1 ]; then
  uv sync --locked --inexact --python 3.12 --extra multilanguage
fi
export VIRTUAL_ENV="$UV_PROJECT_ENVIRONMENT"
export COMPONENT_DSH_PYTHON_BIN="$VIRTUAL_ENV/bin/python"
export PYTHONPATH="$REPO/src"
export PYTHONNOUSERSITE=1

NODE="${COMPONENT_DSH_NODE_BIN:-}"
if [ -z "$NODE" ] && [ -x "${NVM_DIR:-$HOME/.nvm}/versions/node/v24.9.0/bin/node" ]; then
  NODE="${NVM_DIR:-$HOME/.nvm}/versions/node/v24.9.0/bin/node"
fi
NODE="${NODE:-$(command -v node || true)}"
if [ ! -x "$NODE" ] || [ ! -x "$REPO/dsh/node_modules/.bin/dsh" ]; then
  echo "ERROR: install Node.js 24.9+ (24.x), then run: cd dsh && npm ci && npm run build" >&2
  exit 2
fi
export COMPONENT_DSH_NODE_BIN="$NODE"
export COMPONENT_DSH_WEB_RUNTIME=1
export PATH="$VIRTUAL_ENV/bin:$(dirname "$NODE"):$PATH"

"$COMPONENT_DSH_PYTHON_BIN" - "$CHECK" <<'PYTHON'
import sys
import docker
from component_method.agent_runtime.dsh_headless import DshHeadlessBackend
from component_method.component_build.extraction.runner import ComponentAgentRunner
from component_method.component_build.pipeline import build_artifact_library
from component_method.workflow.workspace_extract import scan

runtime = DshHeadlessBackend(api_key="", base_url="")
try:
    runtime.validate_runtime()
except RuntimeError as error:
    sys.exit(f"ERROR: {error}")
print(f"Python {sys.version.split()[0]}: {sys.executable}; Node.js {runtime._node_version()}")
try:
    client = docker.from_env(timeout=5)
    try:
        client.ping()
    finally:
        client.close()
except (docker.errors.DockerException, OSError) as error:
    print(f"WARNING: Docker unavailable ({error}); full validation requires Docker.", file=sys.stderr)
    if sys.argv[1:] == ["1"]:
        sys.exit(1)
else:
    print("Docker: ready")
PYTHON
if [ "$CHECK" = 1 ]; then
  exit 0
fi

export OPENAI_BASE_URL="${OPENAI_BASE_URL:-${OPENAI_API_BASE:-http://127.0.0.1:1/v1}}"
export COMPONENT_DSH_MODEL="${COMPONENT_DSH_MODEL:-${MODEL_NAME:-dummy}}"

# Canonicalize before changing cwd. Never start the interactive Agent in the software tree.
layout="$("$COMPONENT_DSH_PYTHON_BIN" - "$DSH_HOME" "$RUN_ROOT" <<'PYTHON'
import sys
from pathlib import Path
from component_method.workspace import external_directory, workspace_home
home = workspace_home()
profile, run = map(lambda p: external_directory(Path(p)), sys.argv[1:])
if profile.is_relative_to(home) or home.is_relative_to(profile):
    sys.exit('DSH_HOME must be separate from the workspace collection')
for path in (home, profile, run):
    print(path)
PYTHON
)"
{
  read -r COMPONENT_WORKSPACES_ROOT
  read -r DSH_HOME
  read -r RUN_ROOT
} <<< "$layout"
export DSH_HOME
mkdir -p "$COMPONENT_WORKSPACES_ROOT/default" "$DSH_HOME"
printf 'Workspaces: %s\n' "$COMPONENT_WORKSPACES_ROOT"
export DSH_TELEMETRY_MODE=DISABLED
export COMPONENT_METHOD_RUN_ROOT="$RUN_ROOT"
export COMPONENT_DSH_METHOD_ROOT="$REPO"
# The release root is optional for the UI; it only appears in the runtime panel
# and is needed by the full pipeline.  Use the sibling layout when present.
if [ -d "$(dirname "$REPO")/offline_artifacts" ]; then
  export COMPONENT_METHOD_RELEASE_ROOT="${COMPONENT_METHOD_RELEASE_ROOT:-$(dirname "$REPO")}"
fi

if [ "$CLI" = 1 ]; then
  exec "$NODE" "$REPO/dsh/plugins/component-method-console/src/terminal.js"
fi

"$COMPONENT_DSH_PYTHON_BIN" -m component_method.web_profile \
  --profile component-method-web \
  --dsh-home "$DSH_HOME"

args=(
  "$REPO/dsh/node_modules/.bin/dsh"
  --profile component-method-web
  --patch "$REPO/dsh/profiles/component-method-web/cordis.patch.yml"
  --host "$HOST"
  --port "$PORT"
)
if [ -n "${DSH_PUBLIC_URL:-}" ]; then
  args+=(--public-url "$DSH_PUBLIC_URL")
fi
if [ -n "${DSH_TRUSTED_HOST:-}" ]; then
  args+=(--trusted-host "$DSH_TRUSTED_HOST")
fi
if [ "$OPEN" = "0" ]; then
  args+=(--no-open)
fi

cd "$COMPONENT_WORKSPACES_ROOT/default"
exec "${args[@]}"
