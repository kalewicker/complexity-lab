# Lifecycle calibration for confirmed categorical motifs

This panel observes one exact categorical motif after it confirms. A fresh prefix uses the dependence-aware confirmation rule at five independent planted folds. The prefix must confirm exactly the planted definition by checkpoint 6. Each later checkpoint tests that frozen definition against read-out labels. [Confirmation calibration](E01-F10-F18-dependent-confirmation-calibration.md) · [Registered lifecycle protocol](../protocols/E01-F10-F18-lifecycle-calibration.json)

## Observation and lifecycle rules

The probe reads exact u32 labels from `clab-inspect --categorical-snapshots` after successful validation of an archived CLTR trace. It uses the three held-out frames in the same 6/1/3 split over 12 sites. A fixed pattern has observed presence when every held-out frame contains an exact placement. With no placements it has observed absence. A mix of matches and misses, a split with too few frames, or a scheduled gap gives unknown coverage.

A copied held-out fold also gives unknown coverage. The adapter checks its full ordered held-out labels within the history, including those in the confirmation prefix. This catches copies with new run IDs, training data, or guard labels. The fixture uses disjoint nuisance labels in fresh probes. A content match alone leaves the date unresolved if a real system generates identical observations at distinct times.

The first checked absence after active presence emits loss. Two checked absences without intervening fresh presence retire the definition. Unknown windows preserve the absence count. Fresh presence after dormancy or retirement reuses the confirmed definition and preserves its original identity. Retention at lag two compares the active sets at the two exact checkpoints. Both endpoints need coverage, and the motif can be retained across an intervening loss and reuse.

## Fixed panel

Each population supplies 240 independently seeded histories. The four timelines share the same admitted definition and checkpoint policy. An absence probe keeps the four motif labels in the trace in reverse order. A short probe contains two apparent matches with the last test frame missing.

| Population | Registered behavior |
|---|---|
| Persistence | Stay active during fresh presence. Preserve unknown coverage during mixed occupancy and a gap. |
| Retirement and return | Lose and retire across complete absences separated by a gap. A copied present fold leaves the motif retired. Fresh presence emits reuse. |
| Retirement and continued absence | Preserve the absence count at a short split. Retire at the second complete absence and remain retired across more absences and a copied present fold. |
| Intermittence | Emit loss and reuse as the motif disappears and returns. A copied absence adds zero retirement credit. See retention across an intervening loss and reuse. |

A history is correct only if the prefix admits the target and every registered probe state, transition, active and archived bit total, and tested retention value matches. The retention checks start at checkpoint 9, when both endpoints belong to the probe phase. The denominator includes all registered histories, including those that fail prefix confirmation or cannot finish. Each population requires at least 227 correct histories for a 90% lower bound, with a family error of 0.05 across four one-sided exact binomial bounds.

```sh
python3 scripts/calibrate_lifecycle.py plan
python3 scripts/calibrate_lifecycle.py smoke build/f10-f18-lifecycle-smoke --evaluator build/release/clab-eval --inspector build/release/clab-inspect
python3 scripts/calibrate_lifecycle.py run build/f10-f18-lifecycle-v1 --evaluator build/release/clab-eval --inspector build/release/clab-inspect
python3 scripts/calibrate_lifecycle.py audit build/f10-f18-lifecycle-v1
```

The smoke run matched all eight histories and 64 probes. The registered run has 4,800 prefix scores with 99 permutations each and 7,200 probe inspections. Each scheduled operation gets one attempt. The result concerns one exact definition under these sampled fixture schedules.

## Calibration result

All four populations passed. Of the 960 registered histories, 940 confirmed the target and matched every registered probe. The remaining 20 missed prefix confirmation and stayed in the denominator. All scheduled scores and inspections resolved. [Run and audit summary](evidence/E01-F10-F18-lifecycle-calibration-v1-summary.json) · [Per-history ledger](evidence/E01-F10-F18-lifecycle-calibration-v1-histories.jsonl)

| Population | Correct histories | One-sided lower bound |
|---|---:|---:|
| Persistence | 234/240 | 94.17% |
| Retirement and return | 233/240 | 93.60% |
| Retirement and continued absence | 237/240 | 95.99% |
| Intermittence | 236/240 | 95.37% |

The confirmed histories recorded 942 losses, 470 retirements, and 705 reuses. All 720 copied observations gave unknown coverage and emitted no transitions. The lag-two comparison had 1,173 positive, 1,412 zero, and 3,175 unavailable results across the 5,760 checked endpoint pairs.

The read-only audit reproduced the report byte for byte. A separate oracle decoded the archived CLTR payloads, recalculated 4,800 ranks, checked 7,200 inspection receipts, and reproduced the transitions, retention values, and four confidence bounds. Both Release tests passed. Each ledger probe lists its checkpoint, evidence, state, events, and retained type count in that order. A null retained count denotes unavailable comparison.

The follow-up tracks two separately confirmed motifs in shared traces and reports bounds when coverage differs between motifs. [Multi-motif lifecycle results](E01-F10-F18-multi-motif-lifecycle.md)
