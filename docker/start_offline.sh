#!/usr/bin/env bash
set -euo pipefail
usage() { printf '用法：./start.sh [--web | --cli]（默认 Web）\n'; }
if (( $# > 1 )); then usage >&2; exit 2; fi
mode=${1:---web}
case "$mode" in
  --web|--cli) ;;
  -h|--help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac
cd "$(dirname "$0")"
root=$(pwd -P)
read -r release < release.txt
socket=/var/run/docker.sock
export DOCKER_HOST="unix://$socket"
unset DOCKER_CONTEXT DOCKER_DEFAULT_PLATFORM
host=$(docker version --format '{{.Server.Os}}/{{.Server.Arch}}')
case "$host" in
  linux/amd64|linux/arm64) arch=${host#linux/} ;;
  *) echo "不支持 $host，仅支持 linux/amd64 和 linux/arm64" >&2; exit 1 ;;
esac
console="component-method/console:$release-$arch"
tools="component-method/toolchains:$release-$arch"
archive="images/$arch.tar"
printf 'Docker 平台：%s\n' "$host"
if ! docker image inspect "$console" "$tools" >/dev/null 2>&1; then
  [[ -f "$archive" ]] || { echo "离线包缺少 $archive" >&2; exit 1; }
  docker load -i "$archive"
fi
for image in "$console" "$tools"; do
  actual=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image")
  [[ "$actual" == "$host" ]] || { echo "$image: 期望 $host，实际 $actual" >&2; exit 1; }
done
for file in submission.py submission_support.py; do
  [[ -f "checkers/$file" ]] || { echo "缺少 checkers/$file" >&2; exit 1; }
done
mkdir -p workspaces .dsh-home
name=component-method-offline
options=(-d -p 127.0.0.1:3080:3080)
if [[ "$mode" == --cli ]]; then
  options=(-it --no-healthcheck -e MODEL_NAME -e OPENAI_API_BASE -e OPENAI_API_KEY)
fi
run=(docker run "${options[@]}" --rm --init --pull=never --name "$name" \
  --user "$(id -u):$(id -g)" --group-add "$(stat -c %g "$socket")" \
  -v "$socket:$socket" \
  -v "$root/workspaces:$root/workspaces" -v "$root/.dsh-home:$root/.dsh-home" \
  -v "$root/checkers:$root/checkers:ro" \
  -e HOME="$root/.dsh-home/home" -e DSH_HOME="$root/.dsh-home" \
  -e COMPONENT_WORKSPACES_ROOT="$root/workspaces" -e CM_OFFLINE_CHECKERS="$root/checkers" \
  -e COMPONENT_MIGRATION_BACKEND=docker \
  -e CM_OFFLINE_IMAGE="$tools" -e COMPONENT_MULTILANGUAGE_IMAGE="$tools" "$console")
if [[ "$mode" == --cli ]]; then
  exec "${run[@]}" --cli
fi
"${run[@]}"
printf '工作区：%s/workspaces\n停止：docker stop %s\n等待 Web 登录链接（Ctrl+C 仅退出日志）…\n' "$root" "$name"
docker logs -f "$name"
