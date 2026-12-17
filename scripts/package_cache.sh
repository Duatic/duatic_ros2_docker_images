#!/usr/bin/env bash
set -euo pipefail

# Run a command with apt and pip pointed at the Duatic package cache.
#
#   package_cache.sh <command> [args...]
#
# The cache endpoints come from the PACKAGE_CACHE build secret (KEY=VALUE lines written by
# build.sh: APT_PROXY, PIP_INDEX_URL, PIP_TRUSTED_HOST). Without the secret the command runs
# unchanged and downloads directly. A secret, unlike a build arg, is not part of the layer
# cache key, so a build that found the cache and one that did not still share cached layers.
#
# The apt proxy config only exists while the command runs and is removed afterwards, so no
# image layer keeps it.

if [[ $# -eq 0 ]]; then
    echo "Usage: $(basename "$0") <command> [args...]" >&2
    exit 2
fi

SECRET=/run/secrets/PACKAGE_CACHE
APT_CONF=/etc/apt/apt.conf.d/99duatic-package-cache

if [[ ! -s "$SECRET" ]]; then
    exec "$@"
fi

# Read the secret as data, never source it.
while IFS='=' read -r key value; do
    case "$key" in
        APT_PROXY) apt_proxy="$value" ;;
        PIP_INDEX_URL | PIP_TRUSTED_HOST) export "$key=$value" ;;
    esac
done <"$SECRET"

cleanup() { rm -f "$APT_CONF"; }
trap cleanup EXIT

if [[ -n "${apt_proxy:-}" ]]; then
    printf 'Acquire::http::Proxy "%s";\nAcquire::https::Proxy "%s";\n' "$apt_proxy" "$apt_proxy" >"$APT_CONF"
fi
"$@"
