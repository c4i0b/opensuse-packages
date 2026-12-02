#!/usr/bin/env bash
# Pre-commit gate: unit-test staged tool changes, lint the specs of every
# staged package.
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
repo="$(repo_root 2>/dev/null || pwd)"

fail=0

# Unit tests whenever their subjects change: a gate nobody runs is not a
# gate (the tests' own docstrings said "run" for months with no caller).
if git diff --cached --name-only --diff-filter=ACMR \
    | grep -qE '^(tests/|tools/.*\.py$)'; then
  (cd "$repo" && python3 -m unittest discover -s tests) || fail=1
fi

pkgs=""
while IFS= read -r file; do
  case "$file" in
    packages/*)
      pkg="${file#packages/}"; pkg="${pkg%%/*}"
      case " $pkgs " in *" $pkg "*) ;; *) pkgs="$pkgs $pkg" ;; esac
      ;;
  esac
done < <(git diff --cached --name-only --diff-filter=ACMR)

[ -z "$pkgs" ] && exit "$fail"
specs=""
for pkg in $pkgs; do
  dir="$repo/packages/$pkg"
  [ -d "$dir" ] || continue
  for spec in "$dir"/*.spec; do
    [ -f "$spec" ] && specs="$specs $spec"
  done
done
[ -z "$specs" ] && exit "$fail"

python3 "$repo/tools/opensuse-lint.py" $specs || fail=1

exit "$fail"
