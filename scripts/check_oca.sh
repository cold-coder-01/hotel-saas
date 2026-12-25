#!/usr/bin/env bash
# Check that the OCA submodules are used unmodified (AGPL-3: unmodified use only, see docs/decisions.md).
# Runs on the host from anywhere in the repo:  bash scripts/check_oca.sh
# Fails if a repo is missing, is not at the commit in odoo/oca/pins.txt, differs from the commit recorded
# in the superproject (once added as a submodule), has local changes or untracked files, or if a link in
# odoo/oca-addons/ is broken or points outside odoo/oca/.
set -uo pipefail
ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$ROOT"
PINS=odoo/oca/pins.txt
fail=0
problem() { echo "FAIL  $*"; fail=1; repo_ok=0; }

while read -r repo branch sha _date; do
  [[ -z "$repo" || "$repo" == \#* ]] && continue
  dir=odoo/oca/$repo
  repo_ok=1
  if ! git -C "$dir" rev-parse --git-dir >/dev/null 2>&1; then problem "$repo: $dir is not a git checkout"; continue; fi
  head=$(git -C "$dir" rev-parse HEAD)
  [[ "$head" == "$sha" ]] || problem "$repo: HEAD is $head, pins.txt says $sha"
  url=$(git -C "$dir" remote get-url origin 2>/dev/null)
  [[ "$url" == "https://github.com/OCA/$repo.git" ]] || problem "$repo: origin is '$url', expected https://github.com/OCA/$repo.git"
  changes=$(git -C "$dir" status --porcelain --untracked-files=all)
  [[ -z "$changes" ]] || problem "$repo: local changes (unmodified use only):"$'\n'"$changes"
  # Once added with `git submodule add`, the superproject records the commit too; it must match.
  recorded=$(git ls-files -s -- "$dir" | awk '$1 == "160000" {print $2}')
  if [[ -n "$recorded" && "$recorded" != "$sha" ]]; then problem "$repo: superproject records $recorded, pins.txt says $sha"; fi
  [[ "$repo_ok" == 1 ]] && echo "OK    $repo @ ${sha:0:12}${recorded:+ (submodule)}"
done < "$PINS"

for link in odoo/oca-addons/*; do
  target=$(readlink "$link")
  if [[ ! -L "$link" ]]; then problem "$link is not a symlink"
  elif [[ "$target" != ../oca/* ]]; then problem "$link points outside odoo/oca/: $target"
  elif [[ ! -f "$link/__manifest__.py" ]]; then problem "$link -> $target has no __manifest__.py"
  else echo "OK    $link -> $target"; fi
done

if [[ "$fail" != 0 ]]; then echo "check_oca: FAILED"; exit 1; fi
echo "check_oca: all OCA code is unmodified and at its pinned commit"
