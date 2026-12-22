#!/usr/bin/env bash
# tag-free.sh <owner/name> <tag>: exit 0 only when GHCR says the tag does not exist.
# Exit 1 it exists, 2 the registry gave no clear answer. Reads GITHUB_ACTOR and GITHUB_TOKEN.
set -euo pipefail

repo="${1:?usage: tag-free.sh <owner/name> <tag>}"
tag="${2:?usage: tag-free.sh <owner/name> <tag>}"
curl_ghcr() { curl --silent --show-error --max-time 30 --config - "$@"; }

token="$(printf 'user = "%s:%s"\n' "${GITHUB_ACTOR:?}" "${GITHUB_TOKEN:?}" |
    curl_ghcr --fail "https://ghcr.io/token?service=ghcr.io&scope=repository:${repo}:pull" |
    python3 -I -c 'import json,sys; print(json.load(sys.stdin)["token"])')" || {
    echo "::error::no registry token; cannot tell whether ${repo}:${tag} exists" >&2
    exit 2
}
types="application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json"
types+=", application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json"
status="$(printf 'header = "Authorization: Bearer %s"\n' "$token" |
    curl_ghcr --head --output /dev/null --write-out '%{http_code}' --header "Accept: ${types}" \
        "https://ghcr.io/v2/${repo}/manifests/${tag}")" || status="none"
case "$status" in
    404) exit 0 ;;
    200)
        echo "::error::${repo}:${tag} already exists; a published version is never overwritten" >&2
        exit 1
        ;;
    *)
        echo "::error::registry answered ${status} for ${repo}:${tag}; refusing to assume it is free" >&2
        exit 2
        ;;
esac
