# Branch review snapshot

On 2026-12-12, a fresh read-only `git ls-remote --heads` returned 39 remote
branches. `remote.json` records each exact head and whether it is an ancestor
of remote main `4386b9d3e219f41807d7185e242979ac046de913` or the integration
snapshot `cdca5b5acb6e7dd08f0c1e29f2393ad96b62a97a`. All objects were available
locally. Of the 39 heads, 34 were ancestors of main, including main itself.
The final-acceptance and HAC-sensitivity heads were ancestors of the integration
snapshot. The integration branch itself was at that snapshot.

Two remote heads were neither main nor integration ancestors:

* `dev/extended-fx-history` (`8ac91bc00f71e4a6b4d1e31d1f65754f62bbbcac`)
  contains a separate expansion of historical FX retrieval budgets and related
  profitability workflows. Its changes are outside the restricted handover;
  retain this branch rather than merge or delete it.
* `dev/holdout-protection-backup` (`a4db4fa00e9f8034b9228aa1e4a6c6b9c835ca99`)
  contains a divergent backup/recovery history, including changes also developed
  in later work. Retain its unique history; patch or ancestry comparison alone
  does not establish that deleting it is safe.

The original checkout had 22 local branches. `local.json` records their heads,
ancestry and patch-unique commits relative to the same remote main. Twenty-one
were ancestors of remote main; the local `dev/profitability-research` head was
not an ancestor but had no patch-unique commits under `git log --cherry-pick`.
The original local `main` was behind remote main at this snapshot. No branch was
deleted or moved by this inventory. Recheck all heads, open pull requests, and
the active worktree before any merge or deletion; this snapshot is not a
permanent claim about later repository state.
