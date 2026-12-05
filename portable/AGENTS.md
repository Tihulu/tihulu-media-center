# Portable Next execution boundaries

These instructions supplement the root stable-first instructions and the
owner's explicit isolated-development authorization. They do not authorize
installation, merge, release, model downloads or production-settings access.

## Before any write

1. Resolve the explicitly assigned `portable-next` worktree using an absolute
   working directory. Verify `git rev-parse --show-toplevel` and the branch
   `feat/portable-next`. Never infer a repository from the tool's default cwd.
2. Use absolute paths or set that verified working directory for every tool.
3. Edit only the paths explicitly assigned by the coordinator. An import or
   similar filename in an older worktree is not permission to edit it.
4. In particular, do not edit `media-acceptance-fixes/source/worktrees/`,
   installed packages, protected snapshots or owner HOME assets.
5. If the scope/branch is wrong or a preexisting change is unexplained, stop
   and report it. Do not reset, checkout, delete or "clean up" that work.

## Evidence and handoff

- Tests must exercise the shipped implementation, not a monkey-patched copy.
- Check each JS runtime module independently; `node --check a.js b.js` does
  not establish that both files were checked.
- Count failures, cancellations, skips and ResourceWarnings honestly.
- No fallback/auto-selection changes merely to make an optional backend pass.
- Report exact changed paths, commands, counts and remaining limitations.
- An agent summary is advisory until independently verified. Keep reports short.
