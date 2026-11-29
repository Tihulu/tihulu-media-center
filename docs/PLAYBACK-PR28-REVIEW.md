# PR #28 bounded review follow-up — 2026-11-29

The owner authorized continued scoped fixes and normal pushes for review.
No main merge, installation replacement, tuner access, model download or
real-model inference was performed by this follow-up.

## Confirmed CI failures and corrections

PR run `46221254169` failed three source-contract checks:

- Installer contract still expected the old source pin and archive variable.
  The installer already selects commit `7b8ccf8b3027eaa2fbac96c021eeb779bb75b51d`
  and resolves `SNAPSHOT_RECORD`. Tests now verify the actual pin/tree and the
  exact resolved-record extraction. No installer pin or Git ref was changed.
- The rollback fixture used an unattested legacy release, now intentionally
  refused by the existing safety gate. Its replacement uses private temporary
  directories, exact pinned notice bytes and a name-bound schema-2 manifest.
  No safety validator was relaxed and no owner directory permissions changed.
- The Appearance contract assumed a single-line shared settings call. It now
  asserts the actual separate file/TV namespaces. The protected original
  `7821769eb7aed576dd426ec18ffce3696d93a00d` reference in mode-parity checks stays.

## Proposed installer alternative

The public historical installer lacks archive-hash verification and network
timeouts, and extracts directly into a fixed directory. The new opt-in
`installer/install-playback-checkpoint.sh` pins the accepted archive hash, uses
bounded HTTPS downloads and private staging, validates archive members, and
refuses existing/symlinked destinations. Cleanup removes only its own stage.
It does not run the installed program or replace a working installation.

Eleven tests exercise correct installation into a disposable directory,
repeat/empty destinations, bad checksums, download failure, symlink components,
traversal/links/duplicate archive entries, and a destination-created race.
All HOME/network effects are isolated; the accepted binary is never executed.

## Cloud review disposition

Cloud analyses used only public project information. Suggestions were not
treated as implementation evidence. In particular:

- Pausing when an old epoch's result is still present is intentional: the
  player must wait for the new seek position's analysis. Moving that guard to
  skip the pause would reintroduce the owner-reported synchronization defect.
- The native reader polls the same result file every 150 ms. A deferred resume
  does not require a newly delivered JSON message; the next poll can process
  the same ready acknowledgement after the asynchronous pause.
- No invented minimum dependency versions, archive-vs-executable hash
  comparison, destructive destination cleanup, or legal certification added.

## Local evidence and limits

- Seven selected pytest suites: **115 passed**.
- Source-only `unittest discover -s tests -p 'test_stable_first_*.py'`: **28 passed**.
- New installer: `bash -n` passed; **11** of the pytest tests cover it.
- No Playback runtime code or accepted release binary/tag changed here.
- Prior native GUI/E2E evidence used delayed ASR stubs; real-model, translation
  and broader hardware acceptance remain separate gates.
- CI after the new push must be verified independently; local success is not
  asserted as a new remote result.
