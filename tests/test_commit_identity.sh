#!/usr/bin/env bash
# Shows that the check accepts the owner and fails for every other case.
set -euo pipefail
check="$(cd "$(dirname "$0")/.." && pwd)/scripts/check_commit_identity.sh"
owner="92534408+Kronus4k@users.noreply.github.com"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
cd "$tmp"; git init -q; git config commit.gpgsign false
commit() { GIT_AUTHOR_NAME=x GIT_AUTHOR_EMAIL="$1" GIT_COMMITTER_NAME=x GIT_COMMITTER_EMAIL="$2" git commit -q --allow-empty -m "$3"; }
expect() { local want="$1" got=0; bash "$check" HEAD~0^! >/dev/null 2>&1 || got=1; [ "$got" = "$want" ] || { echo "FAIL: $2"; exit 1; }; echo "ok: $2"; }
commit "$owner" "$owner" "base"
commit "$owner" "$owner" "owner commit";                     expect 0 "owner is accepted"
commit "$owner" "noreply@github.com" "website commit";       expect 0 "GitHub website commit is accepted"
commit "bot@example.com" "$owner" "other author";            expect 1 "other author fails"
commit "$owner" "bot@example.com" "other committer";         expect 1 "other committer fails"
commit "$owner" "$owner" "$(printf 'work\n\nCo-Authored-By: Bot <bot@example.com>')"; expect 1 "co-author line fails"
