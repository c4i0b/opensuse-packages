set shell := ["bash", "-cu"]

repo          := justfile_directory()
OBS_NAME      := "Caio Bruno"
OBS_EMAIL     := "cbrunofb@gmail.com"
OBS_ARCH      := "x86_64"

export OBS_USER := "caiobruno"
export OBS_API  := "https://api.opensuse.org"
export OBS_REPO := "opensuse_tumbleweed"

# Recipes run inside the ephemeral tooling container (compose.yml); CI and
# hosts with a full toolchain set OPENSUSE_PACKAGES_DIRECT=1
runner := `[ "${OPENSUSE_PACKAGES_DIRECT:-}" = 1 ] || printf 'podman compose run --rm tooling'`

@default:
    just --list --unsorted

# Build (or rebuild) the tooling container image; also points git at the
# versioned hooks (idempotent). Re-run after Containerfile changes.
image:
    #!/usr/bin/env sh
    set -eu
    podman compose build tooling
    git config core.hooksPath .githooks

# Interactive bash in the tooling container (repo bind-mounted at /app)
shell:
    {{runner}} bash

# Lint changed spec files (catches CI-only mistakes locally; run before push)
lint:
    {{runner}} python3 tools/opensuse-lint.py

# Lint every spec under packages/
lint-all:
    {{runner}} python3 tools/opensuse-lint.py --all

# Unit tests for the Python modules in tools/ (offline, fixtures only)
test:
    {{runner}} python3 -m unittest discover -s tests

# Local pre-flight RPM build of one package, gated on rpmlint errors
build pkg:
    {{runner}} tools/build.sh {{pkg}}

# Smoke-test a built package: install the RPMs in the ephemeral container
run pkg +args:
    {{runner}} tools/run.sh {{pkg}} {{args}}

# Sync one package to OBS (lint gate runs first; confirm before commit)
push pkg msg:
    {{runner}} tools/push.sh {{pkg}} "{{msg}}"

# Fetch the current sources of one package (fetch.sh)
fetch pkg:
    {{runner}} "{{repo}}/{{pkg}}/fetch.sh"

# Bump a package version (runs its bump.sh)
bump pkg version:
    {{runner}} "{{repo}}/{{pkg}}/bump.sh" "{{version}}"

# Create (or re-apply) the OBS project meta (force=1)
# Create or update the OBS project (re-apply the meta; force=1 overrides
# an existing project — fedora-packages setup model)
setup force="0":
    {{runner}} tools/setup-obs.sh {{force}}

# Create the OBS package metadata from the spec, then check it out
new-pkg pkg:
    {{runner}} tools/new-pkg.sh {{pkg}}

# Ensure an up-to-date osc working copy of one package
checkout pkg:
    {{runner}} tools/checkout.sh {{pkg}}

# Raw osc inside the tooling container
osc +args:
    {{runner}} osc -A {{OBS_API}} {{args}}

# Show OBS build results of one package
results pkg:
    {{runner}} osc -A {{OBS_API}} results "home:{{OBS_USER}}" "$(basename {{pkg}})"

# Whole-project build status snapshot (all packages, all repos/arches)
status:
    {{runner}} osc -A {{OBS_API}} results "home:{{OBS_USER}}"

# Watch in-flight builds; alerts on each fresh failure as it appears.
# fail_fast=1 stops at the first failure instead of waiting for all builds.
watch interval="90" deadline="7200" fail_fast="0":
    {{runner}} tools/watch-build.sh {{interval}} {{deadline}} {{fail_fast}}

# Show the OBS buildlog of one package (default opensuse_tumbleweed x86_64)
log pkg repo=OBS_REPO:
    {{runner}} osc -A {{OBS_API}} buildlog "home:{{OBS_USER}}" "$(basename {{pkg}})" {{repo}} {{OBS_ARCH}}

# Prepend a dated entry to <pkg>/<name>.changes (host-side: opens $EDITOR)
vc pkg:
    #!/usr/bin/env bash
    set -euo pipefail
    name="$(echo {{pkg}} | cut -d/ -f2)"
    f="{{repo}}/{{pkg}}/${name}.changes"
    ts="$(date -u +"%a %b %e %H:%M:%S UTC %Y")"
    tmp="$(mktemp)"
    {
      printf -- "-------------------------------------------------------------------\n"
      printf -- "%s - %s <%s>\n\n" "$ts" "{{OBS_NAME}}" "{{OBS_EMAIL}}"
      printf -- "- \n\n"
      cat "$f"
    } > "$tmp"
    mv "$tmp" "$f"
    "${EDITOR:-vi}" "$f"
