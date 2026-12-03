# Exact motif history across observation gaps

This first T10 reference consumes dated support artifacts for one declared categorical scope. It tracks ordered motif definitions from the frozen single-motif code. The fixture pairs F10 confirmation, loss, retirement, and reuse with F18 gaps in sampling. [Registered protocol](../protocols/E01-F10-F18-motif-history.json) · [Frozen motif code](E01-categorical-motif-heldout.md)

The input is JSON Lines. A header names the scope, code, and policy. Each subsequent row supplies a strictly increasing checkpoint, its coverage, and zero or more supported motif artifacts.

```jsonl
{"schema":"categorical.motif_history_windows.v1","scope":"fixed-categorical-scope","model":"categorical.frozen_motif.v1","policy":{"minimum_support_windows":3,"minimum_checkpoint_span":2,"retire_after_complete_absences":2,"retention_lag":2}}
{"checkpoint":0,"coverage":"complete","motifs":[{"pattern":[10,11],"support_id":"evidence-0","occurrence_ids":["site-0","site-7"]}]}
{"checkpoint":1,"coverage":"unknown","motifs":[]}
```

The motif ID hashes the versioned ordered label sequence. Occurrence IDs and multiplicity are separate. The artifact producer supplies support IDs for eligible independent evidence. Replaying the same support ID for a motif adds zero credit toward confirmation. The fixture requires three distinct support IDs spanning at least two checkpoint intervals. On confirmation the reference records the checkpoint and adds the motif to the archive.

A complete window can establish absence. Under the fixture policy, the first complete miss of an active motif emits a loss and makes it dormant. The second complete miss retires it. An unknown window emits no transitions and leaves the previous absence count intact. A supported return after dormancy or retirement emits reuse with the original identity and confirmation checkpoint.

Every output window records active and archived types and their definition bits. Active totals are unavailable with unknown coverage. At the declared lag, retained totals count identities active at both the current and exact earlier checkpoint. They are unavailable if either endpoint is missing or unknown. The archive records all confirmed definitions, including retired ones. The bit total is the gamma-coded width plus 32 bits per label, counted once per distinct definition.

## Readiness

```sh
python3 scripts/check_motif_history.py plan
python3 scripts/check_motif_history.py smoke --out build/f10-f18-motif-history-smoke
python3 scripts/motif_history.py build/f10-f18-motif-history-smoke/group-000/1/windows.jsonl
python3 scripts/check_motif_history.py audit build/f10-f18-motif-history-smoke
```

All six smoke histories matched the authored states, events, and totals across 90 checkpoints, including when invoked through the JSONL CLI. The CLI rejected duplicate checkpoints, duplicate motif and occurrence records, evidence supplied for unknown coverage, and an incompatible model ID. The archive audit caught a substituted stream and retained a missing stream in the denominator. Omitting the earlier retention checkpoint left the lag value unavailable. Both Release tests passed. [Smoke evidence](evidence/E01-F10-F18-motif-history-v1-smoke.json)

Use `development` in place of `smoke` with a fresh output directory for the 20-group roster. It tests occurrence multiplicities 1, 4, and 16 against the same authored timelines. This milestone covers exact identity and lifecycle from supplied support artifacts. Motif discovery, support calibration, and validated composition edges remain separate requirements.

## Development results

All 60 histories from registration commit `bab671c91812e8b72a1d7d950eb1d21d412c5dbc` matched the registered timeline across 900 checkpoints. The read-only audit reproduced the report byte for byte, and the JSONL CLI matched every history digest. Every group gave identical identities, events, and active, retained, and archived totals with 1, 4, or 16 occurrences per motif. [Per-history ledger](evidence/E01-F10-F18-motif-history-v1-histories.jsonl)

| Checkpoint | Active definition bits | Retained definition bits at lag two | Archived definition bits | Event |
|---:|---:|---:|---:|---|
| 4 | 166 | Unavailable | 166 | Both motifs confirm |
| 5 | 99 | 0 | 166 | Motif A becomes dormant |
| 6 | Unavailable | Unavailable | 166 | Coverage is unknown |
| 7 | 99 | 99 | 166 | Motif A retires |
| 8 | 166 | Unavailable | 166 | Motif A returns with its original identity |
| 12 | 0 | Unavailable | 166 | Both motifs become dormant |
| 14 | 67 | 0 | 166 | Motif A returns again |

Each history recorded two confirmations, four losses, three retirements, and three reuses. Missing coverage emitted none of those events. At checkpoint 14 the archive still held both confirmed definitions, while the active total accounted only for the motif present in that window. The raw archive is at `build/f10-f18-motif-history-development-v1`. [Summary and checkpoint totals](evidence/E01-F10-F18-motif-history-v1-summary.json)

The extractor-linked follow-up uses held-out trace output as the source of support artifacts. [Extractor history results](E01-F10-F18-extractor-history.md)
