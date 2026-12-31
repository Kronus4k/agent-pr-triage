#!/usr/bin/env bash
# Every commit must belong to the repository owner. Co-author lines are not allowed.
# Usage: scripts/check_commit_identity.sh [revision or range]   (default: HEAD, all history)
set -euo pipefail
range="${1:-HEAD}"
owner="92534408+Kronus4k@users.noreply.github.com"
web="noreply@github.com"   # GitHub's own committer for changes made on the website
bad=0
commits="$(git rev-list "$range")"
for c in $commits; do
  author="$(git show -s --format=%ae "$c")"
  committer="$(git show -s --format=%ce "$c")"
  if [ "$author" != "$owner" ]; then echo "$c: author is $author"; bad=1; fi
  if [ "$committer" != "$owner" ] && [ "$committer" != "$web" ]; then echo "$c: committer is $committer"; bad=1; fi
  if git show -s --format=%B "$c" | grep -qiE '^[[:space:]]*(co-authored-by|generated (with|by)|assisted-by)'; then
    echo "$c: message has a credit line"; bad=1
  fi
done
if [ "$bad" -eq 0 ]; then echo "Commit identity check passed."; fi
exit "$bad"
