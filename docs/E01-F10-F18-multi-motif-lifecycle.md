# Motif-specific lifecycle coverage

The original history format assigns one coverage decision to a whole window. Version 2 accepts positive observations and checked absences separately for each motif. A known absence can therefore advance loss or retirement even when another motif has unresolved coverage. [Single-motif calibration](E01-F10-F18-lifecycle-calibration.md) · [Registered protocol](../protocols/E01-F10-F18-multi-motif-lifecycle.json)

## History format

Select `categorical.motif_history_windows.v2` in the JSONL header. The model, policy, and motif observation fields use the existing format. A window lists the confirmed or candidate definitions supported in `motifs` and the already tracked definitions checked absent in `checked_absent`. Every other tracked motif has unknown coverage. Each definition may occur at most once, and a definition with a positive observation cannot also appear in the checked absence list. Reusing a support ID for the same definition gives unknown coverage for that definition and leaves its lifecycle state intact.

The output schema is `categorical.motif_history.v2`. The lower active bound counts confirmed definitions observed active. The upper bound also counts confirmed definitions whose coverage is unknown. Lagged bounds intersect the lower and upper active sets at the two exact endpoints, counting each identity once. An absence at either endpoint excludes that motif from both bounds. The exact totals are populated when the respective bounds agree. A missing earlier checkpoint leaves retention unavailable. The archive continues to count confirmed definitions.

## Registered calibration

Each history has two separately generated prefixes, one for each disjoint four-label definition. Both definitions must confirm by checkpoint 6 under the calibrated five-window rule with rank cutoff 1/30. The prefixes offer independent nomination opportunities on separate traces. The subsequent probes observe both definitions on the same 12-site trace. Each uses three held-out frames, with fresh present, reversed absent, and mixed placements, as well as a gap, a short fold, and a stale copy in the timelines below.

| Population | Primary check |
|---|---|
| Crossed gaps | A known loss or reuse for one motif proceeds while the other has mixed occupancy. Only the uncertain contribution widens the bound. |
| Stale fold | A copy of earlier joint presence advances neither motif. Fresh returns after retirement reuse the original identities. |
| Whole gaps | Both motifs have unknown coverage during a gap or short fold. Later checked absence bounds retention even when the earlier endpoint is unknown. |

Each group has 240 histories. The gate requires at least 226 histories per group with both confirmations and every registered probe correct. Three one-sided exact binomial bounds use a simultaneous 95% confidence requirement for a correct-history rate of at least 90%. Prefix misses, unresolved observations, and unstarted histories count against the fixed denominators. The budget is 7,200 prefix scores at 99 permutations each and 4,800 probe inspections.

```sh
python3 scripts/calibrate_multi_motif_lifecycle.py plan
python3 scripts/calibrate_multi_motif_lifecycle.py smoke build/f10-f18-multi-smoke --evaluator build/release/clab-eval --inspector build/release/clab-inspect
python3 scripts/calibrate_multi_motif_lifecycle.py run build/f10-f18-multi-v1 --evaluator build/release/clab-eval --inspector build/release/clab-inspect
python3 scripts/calibrate_multi_motif_lifecycle.py audit build/f10-f18-multi-v1
python3 scripts/motif_history.py build/f10-f18-multi-v1/crossed_gaps-000/windows.jsonl
```

The separate smoke roster matched all six histories and 42 probes. The calibration concerns lifecycle tracking after separate confirmation at one observation budget. Joint discovery and confirmation from the mixed trace remain open.

## Calibration result

All three registered populations passed. Both motifs confirmed and every probe matched in 691 of 720 histories. The remaining 29 histories missed at least one prefix confirmation and stayed in the denominator. The run resolved all scheduled observations. [Run and audit summary](evidence/E01-F10-F18-multi-motif-lifecycle-v1-summary.json) · [Per-history ledger](evidence/E01-F10-F18-multi-motif-lifecycle-v1-histories.jsonl)

| Population | Correct histories | One-sided lower bound |
|---|---:|---:|
| Crossed gaps | 228/240 | 91.10% |
| Stale fold | 233/240 | 93.80% |
| Whole gaps | 230/240 | 92.15% |

In every jointly admitted crossed-gap history, motif B recorded a loss at checkpoint 10 while motif A had unknown coverage. Motif A recorded reuse at checkpoint 12 while motif B had unknown coverage. The 240 stale-fold windows emitted zero transitions. Across all 3,600 tested lag pairs, the replay produced 1,713 exact totals and 1,887 bounded totals.

The read-only audit reproduced the report byte for byte and preserved the earlier single-motif and authored-history reports. An independent scan recovered all 7,200 prefix ranks and 4,800 probe inspections from the receipts and trace bytes and reproduced the lifecycle results and confidence bounds. Both Release tests passed. In the ledger, each probe lists checkpoint, motif states, evidence, events, active type bounds, and retained type bounds. Motif values follow the A, B order.

The confirmation follow-up fits both definitions from the same mixed training frames and uses held-out order tests for the two declared label families. [Joint confirmation results](E01-F10-F18-joint-confirmation.md)
