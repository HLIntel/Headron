#!/usr/bin/env bash
# Build headron-verify for every platform a release carries, then hold this host's own binary to its answers.
#   cmd/headron-verify/build.sh <tag> <empty output folder outside the repository>
# Static and path-free, with no VCS stamp: the same commit and Go version give the same bytes on any host. The tag
# is stamped in, because the release job tags on the server and its checkout then holds no such tag.
set -euo pipefail

tag="${1:?usage: build.sh <tag> <output folder>}"
out="${2:?usage: build.sh <tag> <output folder>}"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
if [ -n "$(ls -A "$out")" ]; then
  echo "REFUSED: $out is not empty, so its digests would cover files this did not build" >&2
  exit 2
fi
cd "$root"
export CGO_ENABLED=0 GOFLAGS=-mod=readonly GOTOOLCHAIN=go1.27.2
host="$(go env GOHOSTOS)/$(go env GOHOSTARCH)"
mine=""
for target in linux/amd64 linux/arm64 darwin/amd64 darwin/arm64 windows/amd64; do
  name="headron-verify-${tag}-${target%/*}-${target#*/}"
  if [ "${target%/*}" = windows ]; then name="${name}.exe"; fi
  GOOS="${target%/*}" GOARCH="${target#*/}" go build -trimpath -buildvcs=false \
    -ldflags "-s -w -X main.release=${tag}" -o "${out}/${name}" ./cmd/headron-verify
  if [ "$target" = "$host" ]; then mine="${out}/${name}"; fi
done
if [ -z "$mine" ]; then
  echo "REFUSED: no release platform is this host (${host}), so no binary here can be run" >&2
  exit 1
fi
said="$("$mine" --version)"
if [ "$said" != "headron-verify ${tag}" ]; then
  echo "REFUSED: the binary says '${said}', not 'headron-verify ${tag}'" >&2
  exit 1
fi
python3 scripts/goverify_conformance_test.py "$mine"
cd "$out"
python3 - headron-verify-* >"headron-verify-${tag}.sha256" <<'PY'
import hashlib
import pathlib
import sys

for name in sorted(n for n in sys.argv[1:] if not n.endswith(".sha256")):
    print(f"{hashlib.sha256(pathlib.Path(name).read_bytes()).hexdigest()}  {name}")
PY
cat "headron-verify-${tag}.sha256"
