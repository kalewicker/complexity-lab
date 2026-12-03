# Fresh calibration of the selectable composition code

The selectable residual code stopped all 60 shuffled development controls at depth one. This follow-up registers a fresh E01c panel at 16 tiles per split, the same budget as the fixed-width calibration. Each of 350 groups supplies a depth-four plant and an independently shuffled world with the same frozen leaves and matching histograms within both folds. The fixture and permutation seeds use a new namespace. [Registered protocol](../protocols/E01-F09-selectable-calibration.json) · [Residual-code development results](E01-F09-residual-code-ablation.md)

Each of 99 draws shuffles the training and held-out folds separately and refits the full learner. Both the leaf baseline and the composed stream pay for the residual selector and any transmitted histogram. The statistic is the total charged held-out gain of the supported prefix. A rank includes the observed statistic and every shuffled result with at least as much gain, including exact ties. The registered cutoff is 1/20.

Two exact one-sided bounds with tail error 1/40 give at least 95% simultaneous coverage. The null must have a false-positive upper bound at most 10%, allowing at most 23 possible false positives out of 350. The sensitivity lower bound must be at least 80%, requiring at least 295 detections. Unresolved and unstarted null worlds count as possible false positives, and unresolved and unstarted plants count as misses. The population trials are the 350 groups. The permutations inside each world set rank resolution.

## Readiness

```sh
python3 scripts/calibrate_composition.py --code selectable plan
python3 scripts/calibrate_composition.py --code selectable smoke --out build/f09-selectable-calibration-smoke
python3 scripts/calibrate_composition.py --code selectable audit build/f09-selectable-calibration-smoke
```

Both smoke plants ranked 1/100. Both shuffled worlds and every one of their draws had zero gain, giving ranks of 100/100. The independent implementation refitted all 396 smoke draws. The audit matched byte for byte, rejected an archive supplied under the wrong code, and preserved malformed and missing cases in their denominators. The fixed-width validation archive still matched its published report. Both Release tests passed. [Smoke evidence](evidence/E01-F09-selectable-calibration-v1-smoke.json)

Run `validation` in place of `smoke` with a fresh output directory. This panel calibrates one whole-chain decision for the declared null and planted effect. Per-level inference and transfer to other budgets remain separate checks.

## Registered results

All 700 worlds and 69,300 refits completed from registration commit `15608117bbed93e3587315a768a4f7edf6f82d84`. Both registered criteria passed. [Per-world ledger](evidence/E01-F09-selectable-calibration-v1-worlds.jsonl)

| Population | Positive observed gain | Rejections | Simultaneous bound |
|---|---:|---:|---|
| Shuffled controls | 0 / 350 | 0 / 350 | False-positive upper bound 1.0485% |
| Depth-four plants | 350 / 350 | 350 / 350 | Sensitivity lower bound 98.9515% |

Every shuffled control stopped at trained depth one and tied all 99 of its surrogate gains at zero. Every observed plant saved 142 bits and ranked 1/100. All 69,300 surrogate refits had zero supported gain. At this budget, the statistic therefore separated the two populations by whether they saved any bits after the full code charges. This establishes the registered bounds for the declared exchangeable shuffle and planted effect.

The read-only audit reproduced the report byte for byte. An independent implementation regenerated all 700 observed fits, reconciled every archived comparison and the exact binomial bounds, and refitted 792 seeded draws from four registered groups. The raw archive is at `build/f09-selectable-calibration-validation-v1`. [Summary and digests](evidence/E01-F09-selectable-calibration-v1-summary.json)
