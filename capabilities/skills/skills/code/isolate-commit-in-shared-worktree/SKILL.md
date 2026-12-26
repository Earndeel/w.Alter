---
name: isolate-commit-in-shared-worktree
description: Use when committing W.Alter changes from a dirty checkout shared with another session, especially when both sessions edit the same file.
---

## Capture the starting point before editing

Run this separately for each affected repo, such as `/walter/core`, `/walter/cognition/context`, or `/walter/docs`. The shared checkout may be live service source. Do not stash, reset, or switch branches there to get a clean tree.

```sh
repo=/walter/core
tmp=$(mktemp -d /tmp/walter-commit.XXXXXX)
head=$(git -C "$repo" rev-parse HEAD)
git -C "$repo" status --short > "$tmp/status.before"
git -C "$repo" diff --cached --binary > "$tmp/index.before.patch"
git -C "$repo" diff --binary "$head" > "$tmp/tracked.before.patch"
```

The last patch includes staged and unstaged tracked changes, not untracked files. Leave pre-existing untracked files alone unless ownership is clear; if you must edit one, save its starting contents separately. Record the paths and hunks you own as you work.

## Extract your delta, not the whole dirty file

```sh
git -C "$repo" worktree add --detach "$tmp/base" "$head"
if [ -s "$tmp/tracked.before.patch" ]; then
  git -C "$tmp/base" apply --index "$tmp/tracked.before.patch"
fi
```

Stop if the baseline does not apply. In the baseline worktree, copy the current versions of **only** your candidate paths from the live checkout, or reproduce your edits there directly. Apply owned deletions there as well. Inspect `git -C "$tmp/base" diff -- <paths>`: because the index holds the starting snapshot, this shows changes made since capture. It does **not** prove those changes are yours; another session may have kept editing. Discard foreign edits only in this scratch worktree, split mixed hunks manually, and verify the entire resulting delta. Then export it:

```sh
git -C "$tmp/base" add -N -- <new-owned-files>  # omit if none
git -C "$tmp/base" diff --binary -- <owned-paths> > "$tmp/mine.patch"
git -C "$repo" worktree add --detach "$tmp/clean" "$head"
git -C "$tmp/clean" apply -3 --index "$tmp/mine.patch"
git -C "$tmp/clean" diff --cached --check
git -C "$tmp/clean" diff --cached
git -C "$tmp/clean" status --short
```

If three-way application conflicts or your work depends on uncommitted foreign changes, stop and resolve or coordinate in isolation; do not import those changes just to make the patch apply. For a shared append-only file such as `/walter/docs/DECISIONS.md`, the simpler route is to append **only your entry** directly to the committed copy in the clean worktree. Never stage that entire file from the live checkout without inspecting its diff.

## Test, commit, and hand off safely

Run tests from the clean worktree so the commit is tested without foreign edits. For Telegram and Engine changes, run `(cd "$tmp/clean/interfaces/telegram" && timeout 200 walter-python -m pytest -q -p no:cacheprovider tests)` and `(cd "$tmp/clean/engine" && timeout 400 walter-python -m pytest -q -p no:cacheprovider tests)`. Check the exit status; do not pipe to `tail` and mistake its success for pytest's. Report any intentional skips. Check the staged diff again before committing with the repo's authorized identity.

Keep the resulting commit reachable, e.g. `git -C "$tmp/clean" branch <unique-handoff-branch> HEAD` after committing. Report the commit hash. Integrate on a clean target or coordinate with the other session before changing the shared checkout; do not cherry-pick blindly into a live tree that already contains the same edits. Verify the commit contains only owned hunks and confirm the other session's changes remain. Compare against the starting snapshot by path and hunk, not just by file count; expect and investigate new differences if the other session is still editing. Remove scratch worktrees only after verifying the commit is reachable and any needed recovery patches have been retained.
