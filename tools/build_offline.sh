#!/usr/bin/env bash
# Build one offline bundle on a connected host that can run both Linux platforms.
set -euo pipefail
cd "$(dirname "$0")/.."
if ! docker buildx version >/dev/null 2>&1; then
  echo '需要 Docker Buildx。请安装后用 docker buildx inspect --bootstrap 确认支持 linux/amd64 和 linux/arm64。' >&2
  exit 1
fi
mkdir -p dist
stage=$(mktemp -d "$PWD/dist/.offline.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
bundle="$stage/component-method-offline"
context="$stage/console"
validation="$stage/validation"
mkdir -p "$context" "$validation" "$bundle/checkers" "$bundle/images"
release="offline-$(date -u +%Y%m%d%H%M%S)"

# Snapshot sources once for both platforms. Do not send local dependencies, keys or workspaces.
{
  git ls-files -z --cached -- src config dsh tools pyproject.toml uv.lock README.md LICENSE THIRD_PARTY_NOTICES.md
  git ls-files -z --others --exclude-standard -- 'src/component_method/*.py' dsh/plugins/component-method-console/src/terminal.js
} | tar --null -T - -cf - | tar -C "$context" -xf -
cp docker/{entrypoint.sh,healthcheck.mjs,requirements-runtime.txt,requirements-embeddings.txt} "$context/"
cat docker/Dockerfile.runtime docker/Dockerfile.offline > "$context/Dockerfile"
cp "$context/src/component_method/component_build/submission.py" \
   "$context/src/component_method/languages/python/submission_support.py" "$bundle/checkers/"
cp docker/start_offline.sh "$bundle/start.sh"
chmod +x "$bundle/start.sh"
printf '%s\n' "$release" > "$bundle/release.txt"

# Separate single-platform loads work with both classic and containerd image stores.
for arch in amd64 arm64; do
  platform="linux/$arch"
  console="component-method/console:$release-$arch"
  tools="component-method/toolchains:$release-$arch"
  build=(docker buildx build --platform "$platform" --load --provenance=false)
  run=(docker run --rm --platform "$platform" --pull=never --network none)
  printf '构建 %s\n' "$platform"
  "${build[@]}" -t "$console" "$context"

  # Reuse the pipeline recipe with the Python base in the same BuildKit build.
  cp "$context/src/component_method/task_execution/runtime_support/runtime_image/Dockerfile" "$validation/Dockerfile"
  "${run[@]}" --entrypoint /opt/component-method/.venv/bin/python "$console" -c '
from component_method.workflow.runtime_environment import TOOLCHAIN
print(TOOLCHAIN.format(base="repo_tools"))
' >> "$validation/Dockerfile"
  "${build[@]}" -t "$tools" "$validation"
  for image in "$console" "$tools"; do
    actual=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image")
    [[ "$actual" == "$platform" ]] || { echo "$image: 期望 $platform，实际 $actual" >&2; exit 1; }
  done

  "${run[@]}" --entrypoint /opt/component-method/.venv/bin/python "$console" \
    -m component_method.web_profile --dsh-home /tmp/profile-check
  "${run[@]}" --entrypoint node "$console" --input-type=module -e \
    'import "./dsh/plugins/component-method-console/src/terminal.js";'
  "${run[@]}" "$tools" bash -ec 'python3 -V; g++ --version; clang --version; javac -version'
  docker save -o "$bundle/images/$arch.tar" "$console" "$tools"
done

archive="component-method-$release-linux-amd64-arm64.tar.gz"
tar -C "$stage" -czf "$stage/$archive" component-method-offline
mv -n "$stage/$archive" dist/
printf '离线包：%s/dist/%s\n' "$PWD" "$archive"
