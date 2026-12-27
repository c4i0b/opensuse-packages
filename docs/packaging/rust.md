# Packaging quirks: Rust

Lessons from the 2026-11 storytold fleet (14 GUI Rust packages) plus
television. The templates carry the mechanics:
[rust-gui](../../templates/rust-gui.spec.tpl) (winit/wgpu apps) and
[rust-source](../../templates/rust-source.spec.tpl) (CLI).

## Vendoring is client-side

`cargo_vendor` is NOT in the OBS server-side service allowlist: the
`_service` fetches the tag server-side (`tar_scm`), and `vendor.tar.zst`
is generated on a dev machine with the template one-liner (tumbleweed
container + `obs-service-cargo_vendor`) and rides `just push` (the rsync
`--filter=P *.tar.zst` uploads it when present, never deletes it). Since
`tools/revendor.sh` the bot regenerates the archive itself (canonical
cargo_vendor in a tumbleweed container, docker on the runner / podman on
dev hosts) and reverts the bump when the re-vendor fails; push-to-obs
re-runs revendor before rsync so the fresh archive is uploaded.

Upstreams shipping their own `vendor/` (path-patched forks): revendor.sh
passes `--tag vendor2` to cargo_vendor (deps land in `vendor2/` beside
the upstream tree). Duplicate git crates (pdfcraft, photocraft) go
through the shared overlay script `tools/pinvendor.py`, which revendor.sh
runs in the container and packs as the Source1 archive (dispatched by the
spec's `vendor-deps` reference — effectcraft joined pdfcraft/photocraft on
that model at 0.25.1).

## `_service` version detection

- `v`-prefixed tags break `set_version` ("unable to detect the version"):
  add `<param name="versionrewrite-pattern">v(.*)</param>` +
  `<param name="versionrewrite-replacement">\1</param>`.
- The parameter is `versionrewrite-pattern` (dash); the gateway rejects
  `versionrewrite_regex`/`versionrewriteregix` spellings.
- Add `<param name="match-tag">v*</param>` alongside `@PARENT_TAG@`. An
  extra tag on the release commit (deckcraft 0.21.0 also carries
  `untagged-<hash>`) can be the one `git describe` returns; the rewrite
  then misses and `set_version` fails "unable to detect the version".
  `match-tag` restricts tag discovery to release tags (red: deckcraft).

## `%cargo_build` is parametric — brace it

- Unbraced `%cargo_build -p name` makes the macro parse `-p` as its own
  option: `Unknown option p in cargo_build()`. Pass cargo flags through
  the braced form `%{cargo_build} -p %{name}`, or `cd` into the workspace
  member directory, or call `%{__cargo} build` directly.
- rpm expands macros **inside comments**: a comment mentioning
  `%cargo_build(...)` triggers the same failure. Never write a literal
  macro call in a comment — describe it in words.

## Unvendored `[patch.crates-io]` entries

cargo validates every `[patch.crates-io]` entry offline, but
`cargo vendor` only emits depended-on crates: unused patch pins
(egui_demo_lib, egui_inspection, ...) abort the build with
"patch location ... does not contain packages matching". Drop them in
`%prep` — one canonical guarded loop
(`compgen -G "vendor/$crate" || compgen -G "vendor/$crate-[0-9]*"`),
carried by the rust-gui template and every craft spec. The digit guard is
load-bearing: a plain `vendor/"$crate"-*` prefix matches siblings
(`hayro-ccitt`/`hayro-syntax` kept the unused `hayro` patch and cargo
aborted — wordcraft 0.20.1). Do not use one `ls -d` for both names: `ls`
exits nonzero when the unversioned literal is absent even if the glob hits.

A git crate that lives in a repo subdirectory can reference files above its
package root (`harfbuzz-subset-sys` at `rust/` compiles
`../../src/harfbuzz-subset.cc`): `cargo vendor` flattens the package, so
those paths land outside the tree and the build dies with "No such file
or directory". Ship the enclosing repo as its own Source pinned to the
lock rev and make the expected relative path resolve to it in `%prep`
(wordcraft symlinks the workspace-root `src`); do not edit the vendored
`build.rs`, cargo rejects the changed checksum. The linter guards both
halves (`vendored-git-rev-drift`, `vendored-git-path-repair`) so a bump
that moves the lock pin fails loud.

Virtual workspaces with extra members (`xtask`, web/gallery apps) must be
built with the shipped package only: `%{cargo_build} -p %{name}`. A
workspace-wide build drags in developer tools whose sources OBS does not
ship (vectorcraft's `xtask` reads `.github/workflows/ci.yml`, dropped by
`tar_scm`) and compiles a much larger dependency graph. When one rustc
still exceeds the worker RAM (solidcraft-engine needed >8 GB), drop cargo
to one job with `export RPM_BUILD_NCPUS=1` before the macro — four such
rustc processes OOM-kill the worker even with the profile/rustflags
mitigations above. The macro already passes `-j${RPM_BUILD_NCPUS}`, so
adding `-j1` to its arguments makes cargo abort with "cannot be used
multiple times".

## Worker OOM (rustc)

The distro RUSTFLAGS inject `-C debuginfo=2` and release profiles use
thin-LTO + `codegen-units=1`: a single rustc can need >4 GB (or >9 GB)
and the worker OOM-kills it (boa_engine is the usual victim; first seen
on aarch64 workers). The canonical mitigation is the **default** in the
rust-gui template and in every craft spec — keep it even where the build
survives without it:

```spec
%global build_rustflags -Clink-arg=-Wl,-z,relro,-z,now -C codegen-units=16 -C debuginfo=0
```

plus, in `%build` before the cargo invocation:

```spec
export CARGO_PROFILE_RELEASE_LTO=false
export CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
```

## Misc

- winit/wgpu dlopen their platform libs: Rust binaries declare no
  automatic rpm deps, so list libX11/libXcursor/libXi/libXrandr/
  libxkbcommon(+x11)/libwayland-client/vulkan-loader as explicit
  `Requires:` (the rust-gui template has the set).
- `%global cargo_install_lib false` for bin-only crates;
  `%global debug_package %{nil}` when the release profile strips.
- `LOCKSTEP_XML_PATH` (zbus lockstep) points at the vendored
  `atspi-common-*/xml` glob — vendor dirs are version-suffixed.
