#!/usr/bin/env bash
# Watch OBS until every package reaches a fresh terminal state, then report
# and exit non-zero if anything failed. Fresh failures are announced as soon
# as a poll sees them, with a dedup key so the same failure is not repeated
# every poll. Uses `osc results --xml`, not --csv: the CSV row keeps the old
# `failed` code even when the result is marked dirty="true" (outdated), so a
# stale result used to look like a fresh failure. Dirty results count as
# pending, never as failures, and clear their alert when a rebuild arrives.
set -euo pipefail

project="home:${OBS_USER:-caiobruno}"
interval="${1:-90}"
deadline="${2:-7200}"  # seconds; 0 disables the timeout
fail_fast="${3:-0}"    # 1 = exit on the first fresh failure (no final verdict)
api="${OBS_API:-https://api.opensuse.org}"
helper="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/obs_results.py"
xml="$(mktemp)"
trap 'rm -f "$xml"' EXIT

fetch() {
    osc -A "$api" results "$project" --xml >"$xml" 2>/dev/null || : >"$xml"
}
classify() { python3 "$helper" <"$xml"; }

declare -A announced=()

# Alert once per (package, target, state); a stale failure that gets a new
# source (dirty result -> PENDING) is dropped and can alert again if it fails.
announce() {
    local pkg="$1" target="$2" state="$3" key="$pkg|$target|$state"
    [ -z "${announced[$key]:-}" ] || return 0
    announced[$key]=1
    printf 'FAILED (new): %s (%s: %s) at %s\n' \
        "$pkg" "$target" "$state" "$(date -u +%H:%M:%S)" >&2
}

# Alerts on new failures and sets SCAN_BAD_COUNT. No command substitution:
# that would run the dedup state in a subshell and alert every poll.
scan_bad() {
    local row kind pkg target state key bad=0
    declare -A now=()
    for row in "$@"; do
        IFS='|' read -r kind pkg target state <<<"$row"
        [ "$kind" = "BAD" ] || continue
        bad=$((bad + 1))
        key="$pkg|$target|$state"
        now[$key]=1
        announce "$pkg" "$target" "$state"
    done
    if [ ${#announced[@]} -gt 0 ]; then
        for key in "${!announced[@]}"; do
            [ -n "${now[$key]:-}" ] || unset 'announced[$key]'
        done
    fi
    SCAN_BAD_COUNT=$bad
}

echo "watching ${project} (poll ${interval}s, timeout ${deadline}s, fail-fast ${fail_fast})..."
empty=0
while :; do
    fetch
    mapfile -t rows < <(classify)
    # A transient osc failure (oscrc mount race, API hiccup) yields no XML:
    # treating that as "nothing pending" would report a false green.
    if [ "${rows[0]:-}" = "EMPTY" ]; then
        empty=$((empty + 1))
        if [ "$empty" -ge 3 ]; then
            echo "error: osc results returned no rows 3x; aborting watch (no verdict)" >&2
            exit 2
        fi
    else
        empty=0
        scan_bad "${rows[@]}"
        bad="$SCAN_BAD_COUNT"
        if [ "$fail_fast" = 1 ] && [ "$bad" -gt 0 ]; then
            echo "fail-fast: ${bad} failure(s) detected; stopping watch" >&2
            exit 1
        fi
        pending=0
        for row in "${rows[@]}"; do
            case "$row" in PENDING*) pending=$((pending + 1));; esac
        done
        [ "$pending" -eq 0 ] && break
        echo "  ${bad} failed, ${pending} build(s) still in flight..."
    fi
    # An outdated result waits for the scheduler to dispatch a rebuild;
    # without a deadline that could hang forever (seen in practice).
    if [ "$deadline" -gt 0 ] && [ "$SECONDS" -ge "$deadline" ]; then
        echo "error: builds still pending after ${deadline}s; if OBS left them outdated, run 'just osc rebuild ${project}'" >&2
        exit 2
    fi
    sleep "$interval"
done

# fresh verdict: do not reuse a snapshot that may have changed while sleeping
fetch
mapfile -t rows < <(classify)
if [ "${rows[0]:-}" = "EMPTY" ]; then
    echo "error: osc results returned no rows at verdict time (no verdict)" >&2
    exit 2
fi

bad=0
for row in "${rows[@]}"; do
    IFS='|' read -r kind pkg target state <<<"$row"
    [ "$kind" = "BAD" ] || continue
    echo "FAILED: ${pkg} (${target}: ${state})"
    bad=$((bad + 1))
done

if [ "$bad" -gt 0 ]; then
    echo "${bad} package(s) failed"
    exit 1
fi
echo "all builds fresh and terminal, none failed"
