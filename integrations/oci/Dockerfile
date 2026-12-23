# The Headron CLI with its own release tree inside, so a first run fetches nothing.
# Needs BuildKit. From the repository root:
#   docker buildx build -f integrations/oci/Dockerfile --build-arg VERSION="$(cat VERSION)" -t headron:local --load .
#   python3 integrations/oci/test.py --image headron:local --mutants
# Use:  docker run --rm --network none -v "$PWD:/work" headron:local route path/to/file
# MCP:  the same with -i and --entrypoint headron-mcp. Writing into the mount needs --user "$(id -u):$(id -g)".
# The image holds Python and git, not the linters or compilers that a gate names.
# The base is a multi-arch index digest, so one pin covers linux/amd64 and linux/arm64.
FROM python:3.13-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS build

ARG VERSION
# Optional: the digest the caller verified for the release tree. Empty accepts the release's own digest file.
ARG TREE_SHA256=""

WORKDIR /src
COPY scripts/requirements.lock.txt scripts/build-requirements.lock.txt scripts/
RUN test "$VERSION" != "" \
    && python -m venv /tmp/tools \
    && /tmp/tools/bin/pip install --no-cache-dir --only-binary :all: --require-hashes -r scripts/build-requirements.lock.txt \
    && python -m venv /opt/headron \
    && /opt/headron/bin/pip install --no-cache-dir --only-binary :all: --require-hashes -r scripts/requirements.lock.txt

COPY VERSION LICENSE pyproject.toml ./
COPY scripts/atlas_cli.py scripts/
RUN test "$(cat VERSION)" = "$VERSION" \
    && /tmp/tools/bin/python -m build --wheel --no-isolation --outdir /tmp/dist . \
    && /opt/headron/bin/pip install --no-cache-dir --no-deps /tmp/dist/*.whl \
    && /opt/headron/bin/pip check \
    && /opt/headron/bin/pip uninstall --yes pip

# The launcher downloads its own version's release, checks its SHA-256, locks it read-only and writes the marker
# it re-hashes on every later run. Nothing here replaces or skips those checks.
WORKDIR /tmp
RUN XDG_CACHE_HOME=/opt/headron-cache /opt/headron/bin/headron --where \
    && marker="/opt/headron-cache/headron/atlas-$VERSION/.headron-release.sha256" \
    && test -f "$marker" \
    && read -r got _ < "$marker" \
    && { test "$TREE_SHA256" = "" || test "$got" = "$TREE_SHA256"; }


FROM python:3.13-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534

ARG VERSION
ARG REVISION="unknown"
LABEL org.opencontainers.image.title="Headron" \
    org.opencontainers.image.source="https://github.com/HLIntel/Headron" \
    org.opencontainers.image.revision="$REVISION" \
    org.opencontainers.image.version="$VERSION" \
    org.opencontainers.image.licenses="MIT"

# A mounted repository belongs to another uid, so git refuses it. safe.directory names that one mount point,
# never '*'. The trade-off: git then obeys that repository's own config, which can name programs to run, so
# mount only a repository you would run git in yourself. It lives in /etc/gitconfig: the launcher drops GIT_*.
# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get install --yes --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system --add safe.directory /work \
    && python -m pip uninstall --yes pip \
    && useradd --system --uid 10001 --user-group --no-create-home --home-dir /tmp headron

# Root-owned and left that way: the runtime user cannot edit the harness or the tree it re-hashes.
COPY --from=build /opt/headron /opt/headron
COPY --from=build /opt/headron-cache /opt/headron-cache

# HOME=/tmp so that `--user <any uid>` still has a writable home.
ENV PATH="/opt/headron/bin:$PATH" \
    XDG_CACHE_HOME="/opt/headron-cache" \
    HOME="/tmp"

WORKDIR /work
USER 10001:10001
# Process 1 ignores a SIGTERM it has no handler for, so `docker stop` waited out its grace period and killed it.
# Python and `headron run` both handle SIGINT.
STOPSIGNAL SIGINT
ENTRYPOINT ["headron"]
CMD ["--help"]
