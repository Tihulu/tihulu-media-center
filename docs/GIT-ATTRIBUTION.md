# Git attribution correction · 2026-12-17

The two initial commits used a local snapshot identity that GitHub associated
with an unrelated account. The repository owner authorized correcting both
author and committer fields to Tihulu. The imported source and upstream credits
are unchanged. Repository attribution does not establish authorship of every
line in an imported tree.

| Purpose | Original object | Corrected object |
| --- | --- | --- |
| Empty root | 728adb9241c13a80298f5d9d128ea4db5467c8a5 | c86fc5ff2820604172fa8e41d7278573a6e43af9 |
| Local source import | 7821769eb7aed576dd426ec18ffce3696d93a00d | e27a1d9989454d454013d54cf28bc1665ac3abfd |
| Installer baseline | 7b8ccf8b3027eaa2fbac96c021eeb779bb75b51d | 3bc08a80d6bb48db12099219b3d6f59982215226 |

The active installer and stable-first tests use the corrected objects so they
work in single-branch clones. The installed-source tree is identical. Original
release tags, the frozen branch, historical audit records and their archived
CI checks retain their original IDs. Use a full fetch for those checks.
The two original signed merges remain in the pre-change backup. Signatures
cannot be transferred to rewritten objects. Existing clones should preserve
local work separately and start from a fresh clone to avoid bringing the old
history back into main.
