#!/bin/sh
set -eu

tag=${1:?Pass a version tag, for example v0.2.0-rc.1}
if ! printf '%s\n' "$tag" | grep -Eq '^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-rc\.[1-9][0-9]*)?$'; then
    printf 'Invalid release tag: %s\n' "$tag" >&2
    exit 1
fi

awk -v heading="## $tag" '
    /^## / { selected = ($0 == heading) }
    selected && $0 != heading { print; if (NF) found = 1 }
    END { if (!found) exit 1 }
' CHANGELOG.md || {
    printf 'No release notes for %s in CHANGELOG.md\n' "$tag" >&2
    exit 1
}
