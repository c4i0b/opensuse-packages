# Automatic updates

Schedule slots are sized from measured bump yield per slot (90 days of
run history, catch-up runs excluded), not even spacing — method and
rationale: agent-skills `gh-actions-conventions` rule 14
(~/Projects/agent-skills/skills/foundations/gh-actions-conventions/SKILL.md).
The same slots apply repo-family-wide (fedora-packages); badges run 2 h
behind each autoupdate slot.

Updates must stay fully automatic: a human should never need to touch a
package to get its next version. This requirement is why the repo is
`-bin`-only (see the source-builds-rejected section in
[conventions.md](conventions.md)).

## autoupdate (the bot)

Scheduled workflow (`.github/workflows/autoupdate.yml`, 3×/day at
01:23/09:23/17:23 UTC +
manual dispatch). Per package,
`packages/<name>/upstream` selects the tracker:

- `owner/repo` → GitHub Releases latest (leading `v` stripped; falls back
  to the latest tag when the repo has no Releases)
- `tags:owner/repo` → latest git tag via `ls-remote` (tags-only repos,
  zero API quota)
- `npm:<package>` → npm dist-tag `latest`
- `commit:[github:|gitlab:|codeberg:|forgejo:]owner/repo` → HEAD commit
  of the default branch; version is the commit date (`YYYY.MM.DD`) and
  the bump also rewrites the `_service` source sha (commits-only
  upstreams — fish-hydro, unimatrix)

Forge knowledge lives in one registry (`FORGES` in
`tools/upstream_resolver.py`, unit-tested in `tests/`): adding a forge
is one entry, and every source form (`owner/repo`, `tags:`, `commit:`)
works against every forge in the registry.

Vendored packages (rust `vendor.tar.zst`, client-side go vendor,
npm-bundle `node_modules.obscpio`, `hermes-agent` wheels) carry an
`upstream` file and bump automatically: after `bump.sh` rewrites the
spec, the bot runs `tools/revendor.sh <pkg>` — the canonical
cargo_vendor service in a tumbleweed container for Rust (docker on the
runner, podman on dev hosts), `go mod vendor` for go,
`fetch.sh --vendor` for npm-bundle/wheels — and **reverts the bump**
when the re-vendor fails (red: solidcraft 0.43.0 bumped with a 0.40.1
vendor Cargo.lock broke the offline build). push-to-obs re-runs
revendor before rsync so the regenerated archive is uploaded (the
obs-rsync `P` filter uploads any artifact present in the workspace).
`tools/opensuse-lint.py` still FAILs on `upstream` for vendor models
revendor.sh does not model (none today).
Opt-outs with no `upstream` file: crunch, fish-hydro, unimatrix (no
releases or tags upstream) and press-start-2p-fonts (raw files, no
versioned source).
A package without an `upstream` file remains opt-out (crunch,
fish-hydro, unimatrix publish no releases or tags; rathole moved to
rathole-org). For the npm-bundle packages a spec bump without
re-vendoring is also caught by the `lockfile-version-drift` lint check
(package-lock.json still pins the old version); for hermes-agent the
`vendor-pin-drift` check guards the shared `==` pins.

The bot commits each bump on a dated `bump/<timestamp>` branch **inside the
autoupdate job**, gates it there with `validate-packages.py` (the same
script validate.yml runs on PRs), then fast-forward-merges the exact gated
SHA to `main` — because GITHUB_TOKEN pushes skip the validate workflow
while push-to-obs still delivers via `workflow_run`
(gh-actions-conventions rule 11; red: ytm-player 2.2.0 landed ungated on a
dead upstream asset and broke OBS). Commit messages follow
`chore(<pkg>): update to <ver>`. Commits made with GITHUB_TOKEN fire no
`push` events, so push-to-obs picks them up through its `workflow_run`
trigger on the autoupdate workflow completing.

Bumping goes through `packages/<name>/bump.sh` when the package has one,
else the central `tools/bump.sh`: spec `Version:`, **every** old-version
occurrence in `_service` (download directory AND asset filename), plus a
`.changes` entry. (Red: the Renovate regex manager bumped only the first
match, freezing ytm-player's asset name at 2.0.0 while the directory said
v2.2.0 — 404 since the 2.1.0 bump.)

Before the resolver writes a TSV line for a newer candidate, it HEAD-probes
the `download_url` service paths the bump would actually rewrite (the
`protocol`/`host`/`path` params; `filename` is a local OBS name). This
catches a release that exists without its spec-named asset before the bump
reaches a branch. The derivation mirrors `tools/bump.sh` and
`tools/bump-date-tag.sh`: the dashed tag in the path is rewritten from
`%global tag` while the dot-sanitized version goes in the filename, and a
`commit:` pin is probed only when its `archive/<sha>` would really be
replaced (`tar_scm` sources are git revisions, not release assets). A
definitive 404/410 skips just that package with a
`::warning::[asset-missing]` line (URL, candidate and current version) and
`ASSET`/`SKIP` stat lines, counted as `asset_probes`/`asset_skips` in
`[rate-summary]`; 403/429 are retried, while 405/5xx and transport errors
are inconclusive and defer to the validate gate. Asset HEADs carry no auth
headers (codeload/objects redirects are unreliable with a token). The pure
helpers in `tools/upstream_resolver.py` are unit-tested in `tests/` with
real `_service` shapes, no network.

To skip or downgrade a release: push a commit whose message is
`autoupdate: override <version>` touching the package dir; the bot
respects the latest override.

## Manual bumps: no automated model

Only packages with no resolvable upstream (crunch, fish-hydro,
unimatrix, press-start-2p-fonts) stay manual; everything else bumps
through the bot. A manual bump must touch all four, in one commit:

1. spec `Version:` (`bump.sh` covers the spec + `_service` + `.changes`
   part),
2. `_service` — **every** old-version occurrence,
3. regenerate `vendor.tar.zst` (the `cargo_vendor` command lives in
   `templates/rust-source.spec.tpl`; the archive is gitignored and
   rsynced to OBS by `push`),
4. prepend the `.changes` entry (`just vc packages/<name>`).

The drift to avoid: bumping only the spec leaves a stale `vendor.tar.zst`
— `%cargo_build` runs offline against the old crates, so the build
passes silently with outdated dependencies. Verify the vendored crates
match the new spec `Version:` before pushing.

## Why not Renovate (rejected)

Renovate is rejected — reds and strip condition in
[DECISIONS.md](../DECISIONS.md). The bot above is the replacement.

## validate (manual PR gate)

The generic `validate.yml` workflow runs on any PR touching
`packages/**`. It:

1. detects which packages changed,
2. checks the spec `Version:` is referenced in the `_service` URL (guards
   against version drift between the two files),
3. HEADs the release asset URL (must return 2xx/3xx, catching dead or
   not-yet-published assets).

## push-to-obs

On merge to `main` (or an autoupdate commit), `push-to-obs.yml` syncs
changed packages to OBS. It is self-contained: it drives `osc` inline,
mirroring `just push`, with no dependency on the local tooling. Secrets:
`OBS_USER`, `OBS_PASSWORD`.

It triggers on `push` to `main` (human commits) and on `workflow_run`
after `auto-merge` or `autoupdate` complete — bot actions run on
GITHUB_TOKEN, and pushes created with GITHUB_TOKEN fire no `push` events.

## auto-merge

`auto-merge.yml` (name: `auto-merge`) merges bot PRs after the
required checks pass: it watches `gh pr checks --watch --fail-fast` before
merging (red: ytm-player 2.2.0 was merged while validate was red over
a 404 asset). It no longer handles version bumps (autoupdate does); what
remains for it is Dependabot keeping GitHub Actions updated.

## Dependabot

Dependabot keeps GitHub Actions updated; its PRs auto-merge after the
workflow-YAML gate above.
