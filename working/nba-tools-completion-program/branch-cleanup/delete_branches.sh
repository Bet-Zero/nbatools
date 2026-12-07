#!/usr/bin/env bash
# Delete the branches listed in branches-to-delete-20261207.tsv (alignment
# pass step 6, approved by B on 2026-12-07). Run from a machine where `gh` is
# logged in with write access to Bet-Zero/nbatools:
#
#   bash working/nba-tools-completion-program/branch-cleanup/delete_branches.sh
#
# A branch is deleted only if it still points at the SHA in the list, so
# anything pushed to it since the list was made is left alone. Every SHA is in
# the list, so a branch can be recreated with:
#   gh api -X POST repos/Bet-Zero/nbatools/git/refs -f ref=refs/heads/<name> -f sha=<sha>
set -u
repo=Bet-Zero/nbatools
list="$(dirname "$0")/branches-to-delete-20261207.tsv"
deleted=0 skipped=0 failed=0
while IFS=$'\t' read -r name sha _reason; do
  [ "$name" = branch ] && continue
  current=$(gh api "repos/$repo/git/ref/heads/$name" --jq .object.sha 2>/dev/null || true)
  if [ -z "$current" ]; then echo "gone      $name"; skipped=$((skipped + 1)); continue; fi
  if [ "$current" != "$sha" ]; then echo "moved     $name"; skipped=$((skipped + 1)); continue; fi
  if gh api -X DELETE "repos/$repo/git/refs/heads/$name" >/dev/null; then
    echo "deleted   $name"; deleted=$((deleted + 1))
  else
    echo "FAILED    $name"; failed=$((failed + 1))
  fi
done < "$list"
echo "deleted $deleted, skipped $skipped, failed $failed"
