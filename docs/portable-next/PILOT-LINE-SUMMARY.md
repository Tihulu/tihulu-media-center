# The portable-next Rust pilot line — campaign summary

Status date: 2026-12-16 (through checkpoint CP170). Branch: `feat/portable-next`.
This file is the consolidated owner-facing summary of the pilot-line campaign
(CP124–CP170); the per-checkpoint records live in `CHECKPOINTS.md` and the
per-campaign evidence in `evidence/`. It is written in English for the
technical record; the owner receives the status in Turkish.

## What the line is

27 Rust pilots of the frozen Python decision halves under
`portable/analysis/` (the installed application is untouched). Each pilot is
a crate under `versions/v0.3.0-portable-next-20261210/<unit>-rs/` with its
recorded cases, its own test suite and its `rust-anything` gate. The version
directory is **not** an installable release: no installer, no tag, no
SHA256SUMS, no merge to `main`, no platform acceptance.

Total recorded cases: **49,629**, matched byte for byte by every pilot.

## Verification levels and their status (all 27 pilots)

| Level | Tool | Result |
|---|---|---|
| Definition of done per pilot | `rust-anything gate` | 27/27 exit 0, 20 checks pass, no FAIL; 49,629/49,629 recorded cases byte-identical; no unsafe, no panic paths, no hardcoded recorded values beyond the marked exemptions |
| Fresh-input fuzz, built-in generator | `rust-anything fuzz` | clean on fresh seeds on every crate |
| Container-marker sweep (top-level) | custom generator + `fuzz --generator` | clean on every crate (multi-seed) |
| Full-pool replay | read-only replica (`sweep.py`, validated byte-exact against the tool) | clean: 103,980 variants in wave 2 plus the per-crate corpora |
| Deep-substitution probe | `deep_probe.py` | clean: **2,154,612 comparisons**, every marker at every nested path of every recorded case |
| Argument-binding spellings | eight-shape wrong-arity probe over every export | clean: zero divergences (CP173 closed tv-tune-rs's 17+2 refusals) |
| Lone-surrogate strings | surrogate-substitution probe over every recorded case | clean: 1,050,562 comparisons across all 27 pilots, zero divergences (CP177 closed the last technical boundary) |
| Checker self-test | `rust-anything selftest --strict` | 15 of 16 planted wrong ports refused, one correct port passed; the one gap is the tool's own documented one (a port printing extra real stdout) |
| Obligations inventory | `rust-anything obligations` | 2,240 obligations inventoried; exports the only complete family; the rest recorded as partial/unknown with the tool's own wording |

## What the campaign found and fixed

The recorded cases alone were not enough. Inputs generated beyond them —
container markers the recorder can encode but the recordings never contained —
exposed **~21,000 divergences across four waves** (14 truthiness, 156 + 19,397
+ 38 marker-decoding, ~1,600 deep-substitution), every one fixed and
re-verified: panics on `unwrap`, pyo3 boundaries refusing non-bool/non-i64
values before the port's own semantics could decide, fabricated
`AttributeError`s for methods that exist on bytes, wrong Python type names in
error text, the interpreter's own keyword-unpacking errors, `dict`-body slice
`KeyError`s, `dict.update` length `ValueError`s, unhashable event types,
per-type concatenation refusals, regex bytes-subject refusals, marker-aware
`py_get`, and pyconv input materialization that decoded marker-shaped dicts.
The divisors and evidence for each wave: CP166–CP168 (markers), CP170 (deep
substitution), CP169 (closing gates), CP165 (fresh-input round that started it),
CP164 (line verification: selftest, port map, report cards).

Two probe-harness bugs produced FALSE mismatches during the campaign and were
fixed and documented rather than hidden: calling both sides with the same
mutable decoded arguments (an original that mutates in place made the port
answer on already-mutated state — 178 phantom mismatches in channel-prefs-rs),
and comparing opaque objects against the recorder's canonical
`{"$repr": "<class>", "text": str(v)}` form with a different spelling
(lyrics-sync-rs, plus PYTHONHASHSEED-dependent tie order for equal-stamp
cues). Both crates were exonerated, not "fixed".

## What is NOT proven (stated plainly, not hidden)

The only open boundary is item 1 (policy). Every technical boundary the
campaigns could measure has been measured and closed.

1. **Full runtime parity** — the pilots reproduce the frozen decision halves
   on recorded and generated inputs; they are not switched on anywhere, no
   public release, install, merge or platform acceptance follows. HOLD
   unchanged (guard `--require-ready` exit 3).
2. **channel-handoff-rs's fresh-input coverage was thin and is now closed** —
   its two untyped exports made every derived generator emit the recording's
   own 90-case corpus, so CP166–CP170 could not generate fresh inputs for it;
   CP172 closed the gap with a hand-crafted generator (real socket-path
   spellings and real marker payloads with boundary values): 800 fresh cases
   over four seeds, all byte-identical.
3. ~~**Lone-surrogate strings**~~ — **closed in CP177**. Measured in CP175
   (17 of 27 crates diverged on inputs no recorded case or generated input
   can reach), then repaired across the whole line: every crate's string
   family works on code points, the markers render by their own canonical
   form on value paths and as Python's `\uXXXX`/`\u{XXXX}` spellings on
   message paths, and the boundary converts the sentinel back into the real
   character. Verified by the surrogate-substitution probe at full scale:
   1,050,562 comparisons across all 27 pilots, zero divergences, with every
   gate still 20/20 over the 49,629 recorded cases.
4. ~~**tv-tune-rs's 17 pyo3 argument-binding refusals**~~ — **closed in
   CP173**: the twelve affected pyfunctions now use the crate's hand-written
   `bind_args` pattern, which spells the interpreter's binding errors exactly,
   including the keyword-first precedence and the "(and N keyword-only
   argument(s))" tail. Verified by an eight-shape probe over all 25
   comparable exports (zero divergences), the gate (20/20, size 1.6x), the
   deep probe (159,977/159,977) and the plain fuzz (1,550/1,550).

## Registry position (unchanged by policy, CP133)

The registry (`docs/portable-next/feature-preservation.json`) keeps the two
global claims false and every `data_fixture_verified` false; the weighted
metric is **30.51% (18.0/59)**. Pilot parity evidence is not a row promotion;
the rows that would move are data-fixture or hardware gated.

## Where the evidence lives

- `CHECKPOINTS.md` — CP124–CP177, Turkish, append-only.
- `evidence/` — one JSON per campaign: CP124–CP131 (feature pilots), CP140
  (version directory), CP136–CP163 (per-pilot gates), CP164 (line
  verification), CP165 (fresh-input round + obligations + claims audit),
  CP166–CP168 (marker waves), CP169 (closing gates), CP170 (deep substitution).
- `rust/PORT_MAP.md` — the tool's own map: 27 of 29 units ported 1:1 (the two
  exceptions are the classes-only `radio_language.py` and the fenced
  `install_oneline.py`), 49,629 cases, no `changed_upstream`.