# From held-out motif scoring to exact history

The shared-site permutation evaluator can emit the observed frozen motif and its held-out placements. The F10/F18 fixture checks that output and feeds it into the exact motif history reference. [Registered protocol](../protocols/E01-F10-F18-extractor-history.json) · [Authored history reference](E01-F10-F18-motif-history.md)

```sh
build/release/clab-eval --categorical-motif-site-evidence 6 1 3 12 99 SEED TRACE.cltr
python3 scripts/check_extractor_history.py smoke build/f10-f18-extractor-smoke --evaluator build/release/clab-eval
python3 scripts/check_extractor_history.py audit build/f10-f18-extractor-smoke
```

The evidence command includes the shared-site permutation CSV and adds `motif_pattern` and `test_placements`. Both fields use space-separated values. A placement has the form `frame:site`, with both coordinates zero-based within the held-out split. The pattern comes from the model fitted on training frames. An unadmitted model leaves both fields empty.

The fixture uses the calibrated 6/1/3 split over 12 sites, 99 draws, and rank cutoff of 0.05. A support artifact requires a complete permutation test, positive charged held-out gain, a passing rank, and at least one placement. The checker reconciles the rank with the draw list, checks the definition charge, and scans the fixture frames independently to verify every reported placement. The support ID hashes the scope and ordered scored folds, so changes to the trace name, guard labels, and draw seed give an exact replay zero additional confirmation credit. The generator assigns fresh nuisance histories to the other planted windows.

For this fixed scope, a window can advance absence only after a valid split and an exact scan of the held-out frames for tracked patterns. A tracked occurrence without support makes coverage unknown. The registered schedule also produces a missing trace and an incomplete split. Each unknown checkpoint leaves the absence count intact. Coverage and retention refer to the sampled held-out frames.

Smoke replay matched 24/24 checkpoints. The development roster reserves 20 fixture histories with 12 checkpoints each. Substitute `development` for `smoke` in the command above and use a fresh archive directory. The roster counts every checkpoint and has no replacement or retry rule. This is an integration check at one observation budget and one planted definition.

## Development result

The registered gate failed. Seventeen of 20 histories and 221 of 240 checkpoints matched the timeline. The extractor supported 136 of 140 fully planted windows, including 19 of 20 aliases. All 40 exact absences, 20 weak-presence windows, 20 missing traces, and 20 incomplete splits received their registered evidence classification. Across the panel, the reference recorded 20 confirmations and 18 each of losses, retirements, and reuses. [Run and audit summary](evidence/E01-F10-F18-extractor-history-v1-summary.json) · [Per-history ledger](evidence/E01-F10-F18-extractor-history-v1-histories.jsonl)

| History | Planted checkpoint | Rank | Downstream result |
|---|---:|---:|---|
| `group-011` | 4 and 10 | 0.08 and 0.06 | Confirmation moved from checkpoint 4 to 9, and checkpoint 10 had unknown coverage. |
| `group-014` | 1 | 0.06 | The aliased fold had unknown coverage under its new draw seed. Retention at checkpoint 3 became unavailable. |
| `group-017` | 3 | 0.06 | Confirmation moved from checkpoint 4 to 9. |

Each missed plant had its exact three placements and positive charged gain. The two delayed histories were still candidates at both complete absences, so neither emitted a loss, retirement, or reuse. All 19 aliases that passed the rank used the original support ID and added zero confirmation credit.

The read-only audit reproduced the failed report byte for byte. A separate scan of archived CLTR bytes verified 440 reported placements and all 20 aliased folds. Recomputed ranks agreed across 200 completed tests and 19,800 draws. The ordinary shared-site command reproduced every shared field on the 220 available traces. The fixed synthetic roster exposes how per-window rank failures propagate through a history. History-level calibration remains open.

The follow-up tested confirmation on fresh histories with five scheduled opportunities and a shared-order control. [Confirmation calibration](E01-F10-F18-confirmation-calibration.md)
