# Decisions

Rejected concepts and the reason each stays rejected. Read before proposing
to change rules, tooling or the build model: relitigating a recorded
decision needs a NEW observed failure, not a better argument. Each entry
carries its strip condition — the change that would reopen it.

- **Renovate for autoupdate** — rejected 2026-11, app uninstalled. Renovate
  + regex managers + an auto-merge workflow ran this repo from 2026-08 to
  2026-11 and produced three real failures: a version bump that rewrote only
  the first `_service` match, freezing the asset filename at an old version
  while the directory said the new one (404 since the following bump); bot
  merges done with GITHUB_TOKEN whose pushes fire no `push` events (no bump
  reached OBS in three months); and a PR merged while validate was red over
  a dead upstream asset. fedora-packages had rejected Renovate for the same
  class of problems. Strip if a NEW observed failure of the autoupdate bot
  shows a class it cannot gate, not a better argument.
- **Source builds (`-bin`-only)** — rejected 2026-08, reversed 2026-11. The
  rejection (vendored deps gitignored, regenerated per dev machine,
  un-automatable) held while updates ran through Renovate PRs and the only
  known vendoring was client-side. It was reversed when two things changed:
  OBS server-side services (`go_modules`) vendor server-side for Go, and
  updates run through our own autoupdate bot, which can be taught whatever
  the repo needs (`tools/revendor.sh`). The 2026-11 conversion validated
  the model end to end on OBS. What would re-reject: a vendor model that
  can neither run server-side nor be automated client-side for the bot.

Entry shape (keep it): concept, rejected date, the observed reds, the strip
condition. Reds name the failure mode, not the package unless the package
is the reproducible provenance.
