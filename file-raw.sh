#!/bin/bash
set -euo pipefail
store="$1"
remote="${2:-origin}"
today="$(date -u +%F)"
old="$(find "$store/raw" -maxdepth 1 -name '*.bin' ! -name "$today.bin" -printf '%f\n' 2> /dev/null | sort || true)"
[ -n "$old" ] || exit 0
export GIT_INDEX_FILE
GIT_INDEX_FILE="$(mktemp -u)"
parent=""
found=0
git ls-remote --exit-code --heads "$remote" raw > /dev/null || found=$?
if [ "$found" -eq 0 ]; then
  git fetch --quiet --depth 1 --filter=blob:none "$remote" raw
  parent="$(git rev-parse FETCH_HEAD)"
  git read-tree "$parent"
elif [ "$found" -ne 2 ]; then
  echo "::warning::Couldn't read the raw branch. Trying again next run."
  exit 1
fi
while read -r name; do
  blob="$(git hash-object -w "$store/raw/$name")"
  git update-index --add --cacheinfo "100644,$blob,${name:0:7}/$name"
done <<< "$old"
tree="$(git write-tree --missing-ok)"
commit="$(git -c user.name=stats-recorder -c user.email=stats-recorder@users.noreply.github.com commit-tree "$tree" ${parent:+-p "$parent"} -m "Raw answers through $(tail -n 1 <<< "$old")")"
git push --quiet "$remote" "$commit:refs/heads/raw"
while read -r name; do rm "$store/raw/$name"; done <<< "$old"
