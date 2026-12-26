# Packaging quirks: general

Hard-won lessons for RPM specs in this repo, not specific to Python.

## Offline dependency models (OBS workers have no network)

OBS build workers are offline, and so are Fedora's official Koji builders
— only COPR workers get external network by default. A fedora-packages
spec that runs `npm install` or `pip`/`uv pip install` at build time
builds there purely on COPR's network (a COPR-only shortcut, never
Koji-viable), so a port must swap in an offline model. For npm apps,
prefer in order:

1. a release tarball that already ships a prebuilt `dist/` — no
   build-time npm at all (the cockpit route in Fedora; our
   `devcontainers-cli`);
2. the npm-bundle model below — same class as Fedora's accepted practice
   of committing a zipped `node_modules` as a lookaside Source, and the
   OBS-canonical one (the cockpit family in openSUSE:Factory uses the
   same `local-npm-registry` + client-side vendoring via
   `obs-service-node_modules`; their `npm install --package-lock-only` →
   `osc service manualrun` update flow is our `fetch.sh --vendor`).

The legacy per-module model (`%nodejs_symlink_deps` from the old Node.js
packaging guidelines) is effectively dead for applications.

Both models below vendor the closure CLIENT-side; OBS only ever installs
from local artifacts. Templates carry the full invariants:
`templates/npm-bundle.spec.tpl`, `templates/python-venv-wheels.spec.tpl`;
the linter FAILs any build-time `npm install` without `local-npm-registry`
and any `pip`/`uv pip install` without `--no-index` (check `offline-build`).

- **npm-bundle** (openclaw, rea-agents): Source0 = registry.npmjs.org
  tarball (via `_service download_url`); `package-lock.json` and
  `node_modules.spec.inc` committed (Source10/Source11, %include'd).
  spec.inc lists every dependency tarball as a Source10000+ registry
  URL with a flat rename (`url#/<flat-name>.tgz` — SRPM provenance,
  the cockpit shape). The real transport is `node_modules.obscpio`:
  the OBS worker auto-unpacks any `*.obscpio` source flat into
  `%{_sourcedir}`, and `BuildRequires: local-npm-registry` serves the
  tarballs to `npm install`. The container is regenerated client-side
  by `fetch.sh --vendor` and uploaded **by a local `just push`** on
  every bump (obs-rsync P filter protects it from CI `--delete`);
  a CI-only push builds against the stale container. Gotchas encoded
  in the template: bundled deps (`"inBundle": true`) are npm-packed
  from the tarball itself; a shipped `npm-shrinkwrap.json` doubles as the lockfile and must
  be removed in %prep (its resolved URLs bypass the local registry); the
  npm CLI needs `BuildRequires: npm-default` (node alone has none) and
  the interpreter is `/usr/bin/node`. Do not pin a Node major: `nodejs24`
  went unresolvable in Tumbleweed after the ICU 78 → 79 bump (its binary
  still required `libicuuc.so.78`), while `nodejs-default` tracks the
  current default. The linter's `node-major-pin` FAIL guards this. Local pre-flight builds expand the
  cpio flat into the package dir via `fetch.sh` (never committed).
- **bundled venv** (hermes-agent): the closure comes from upstream's lock
  (uv.lock) via `uv export --frozen`, downloaded client-side into
  `wheels.tar.zst` (pushed via the `--filter='P *.tar.zst'` protection, like
  rust vendors); `requirements.txt` committed as Source2. OBS-side:
  `BuildRequires: python31X-uv` (single-spec: binary `python314-uv`, NOT
  `python-uv`) + `python314`, `uv venv` under `%{_libdir}`, installs with
  `--no-index --find-links --no-deps`, the project itself via
  `--no-build-isolation` with setuptools/wheel preinstalled from the vendor
  set. Not Fedora-canonical (per-module packaging; a bundled venv there
  needs a Packaging Committee exception) — acceptable for a home OBS
  project, and the only offline path: no `obs-service` for PyPI exists
  (Factory ships one for cargo/go_modules/node_modules/... but nothing
  PyPI). The `==` pins shared by spec and `fetch.sh` are kept in sync by
  the `vendor-pin-drift` lint check.

## Prebuilt binaries and strip

- **Bun prebuilts must disable strip**: `%global __os_install_post %{nil}`.
  Without it, OBS brp strips the ELF and the binary falls back to the Bun
  CLI (Bun single-file executables append their payload after the ELF
  section that strip removes).
- **Electron bundles must disable strip too** (`%define debug_package
  %{nil}` + `%global __strip /bin/true`): stripping corrupts the embedded
  snapshot (fedora-packages red — this corrects the earlier "electron is
  strip-safe" claim).
- Go and Rust prebuilts are **strip-safe** and must NOT add the macro.

## PREBUILT_ORIGIN registry

Register every prebuilt package in `PREBUILT_ORIGIN` (`tools/opensuse-lint.py`):
classify it as `"bun"` (single-file exe, payload appended, needs
`__os_install_post %{nil}`; the lint FAILs without it) or
`"go"`/`"rust"`/`"electron"` (strip-safe). Unknown prebuilts produce a WARN
until classified.

## rpmlintrc filters

- Per-package `<name>.rpmlintrc` with `addFilter(...)` is honored by OBS
  (loaded from SOURCES) and locally by `just build`.
- `tools/rpmlintrc` mirrors OBS's global filter set (`dist/obs-rpmlintrc`)
  to silence local-only noise. The three mirrors and why:
  - `no-changelogname-tag` — OBS merges `<pkg>.changes` into `%changelog`.
  - `python-bytecode-inconsistent-mtime` — OBS normalizes bytecode mtimes
    at install.
  - `files-duplicate` — `.pyc` + `.opt-1.pyc` from
    `%python3_pyproject_install`; the regex covers `files-duplicated-waste`
    too.
- Because the mirror only matches some packages, rpmlint reports its
  patterns as `E: unused-rpmlintrc-filter` locally on unrelated builds —
  the `just build` gate ignores those, but STILL fails on unused filters
  from per-package rpmlintrc. Those are pushed to OBS, where stale filters
  show as `E: unused-rpmlintrc-filter` on the src package — non-fatal, but
  noisy. Only add filters that match on OBS, and prune stale ones.
- Prefer rewording the spec `Summary`/`%description` over a spelling
  filter.

## Directory ownership

Icon and completion directories need explicit `%dir` ownership: OBS
check-filelist FAILs if dirs under `%{_datadir}/icons/hicolor/*/apps/`,
`%{_datadir}/zsh/` or `%{_datadir}/fish/` are not owned by the package.
`just lint` catches this before pushing.

## Upstream-churned optional payload

Patch releases rename, drop and reintroduce files without warning:

- **Fish plugins** drop vendor dirs between releases (autopair 2.1.0
  ships only `conf.d`). The guarded `install_vendor` helper skips missing
  dirs, so %files must be derived from what %install actually placed in
  the buildroot: write the paths (with `%dir` lines) to
  `%{_builddir}/%{name}-files.txt`, assert it is non-empty and use
  `%files -f`. A hardcoded glob fails `Directory not found` (linter rule
  `guarded-install-filelist`).
- **Electron / RPM repackage payloads** churn metadata too
  (opencode-desktop-bin 2.6.7 dropped `usr/share/metainfo` and the
  electron-builder `LICENSE.electron.txt`/`LICENSES.chromium.html`
  notices, gained a second desktop entry, and made the bundled launcher
  a symlink into the CLI package). Loop `usr/share/applications/*.desktop`,
  install metainfo and notices only when present (`[ -f ... ] || continue`)
  into `%{_datadir}/metainfo` / `%{_datadir}/licenses/%{name}`, seed a
  generated `%files -f` list with the wrapper (rpm rejects an empty list),
  derive the launcher from the bundle instead of parsing desktop files,
  and `Requires:` the CLI package. Do not ship a top-level symlink into
  that CLI: upstream anchors it at `/opt/OpenCode` (e.g.
  `../../usr/bin/opencode`), so relocating the bundle to `%{_libdir}`
  breaks the relative target and OBS brp-25-symlink fails `ERROR: link
  target doesn't exist ...` (red: opencode-desktop-bin 2.6.7). Remove the
  link and exec the CLI directly from the wrapper; adding the CLI to
  `BuildRequires` is not a fix and breaks Slowroll when the distro's CLI
  package is unresolvable (`nothing provides opentui = 0.8.4 needed by
  opencode`). Linter rule `optional-upstream-metadata`.

## ExclusiveArch

Archful `-bin` packages must declare `ExclusiveArch` matching the
architectures upstream actually publishes (missing it makes OBS fail the
excluded arches instead of skipping them).
