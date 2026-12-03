# F08 calibration with driver-conditional permutations

This E01c panel calibrates the one-step binary forecast from the F08 development fixture at a single observation budget. Each of 350 fresh groups supplies an independent, common-drive, and coupled world. The three worlds share a target tape, and the common-drive and coupled worlds also share a source tape. Each trace provides 512 training snapshots, one guard, and 513 test snapshots. The test scores 512 targets. [Registered protocol](../protocols/E01-F08-dependence-calibration.json) · [F08 development fixture](E01-F08-passive-dependence.md)

The two nulls make source bits exchangeable among history positions with the same driver, conditional on the observed driver and target tapes and the source count in each group. The independent source is fair. The common-drive source is a noisy copy of the measured driver. The test shuffles the source separately within each driver group and fold, leaving the target and driver tapes and the guard alone. The last source observation in each fold has no successor within that fold and stays outside the shuffle. An archive retains the observed traces and all shuffled train and test contingency tables.

Each of 99 draws refits the rich binary Jeffreys predictor. The baseline uses the current target and driver, so its loss is identical across draws. The statistic is signed held-out gain per target. The rank compares exact rational rich-model likelihoods, including ties in the upper tail. A world rejects at a rank of at most 1/20.

Three one-sided exact binomial bounds with tail error 1/60 give at least 95% simultaneous coverage. Each null's upper bound must be at most 10%, which permits at most 23 possible false positives out of 350. The coupled sensitivity lower bound must be at least 80%, which requires at least 297 detections. Unresolved and unstarted nulls count as possible false positives, and unresolved and unstarted plants count as misses. The groups provide independent trials within each population. The 99 permutations inside each world set rank resolution.

## Readiness

```sh
python3 scripts/calibrate_module_dependence.py plan
python3 scripts/calibrate_module_dependence.py smoke --out build/f08-dependence-calibration-smoke
python3 scripts/calibrate_module_dependence.py audit build/f08-dependence-calibration-smoke
```

All six smoke worlds and 594 permutations completed. Both coupled worlds ranked 1/100. The four nulls ranked between 18/100 and 95/100. The read-only audit reproduced the report byte for byte, rejected a changed driver margin, and kept a missing case in the denominator. Checks reproduced the original forecast losses, confirmed that exact ties count toward the upper tail, and verified the population count gates. Both Release tests passed. [Smoke evidence](evidence/E01-F08-dependence-calibration-v1-smoke.json)

The `validation` command uses a fresh directory and the reserved roster. This calibration concerns the supplied driver, the declared exchangeable source generators, and the fixed training and test windows.

## Registered results

The panel ran from registration commit `e648ac812f6ffeb00ffa277b562bcdc4453bbd3b`. All 1,050 worlds and 103,950 permutations completed. The three registered population criteria passed. [Per-world ledger](evidence/E01-F08-dependence-calibration-v1-worlds.jsonl)

| Population | Rejections | Observed rate | Simultaneous bound |
|---|---:|---:|---|
| Independent | 13 / 350 | 3.71% | False-positive upper bound 6.5032% |
| Common drive | 13 / 350 | 3.71% | False-positive upper bound 6.5032% |
| Coupled | 350 / 350 | 100% | Sensitivity lower bound 98.8370% |

Every coupled world ranked 1/100, with a median held-out gain of 0.2319 bits per target. The 26 null rejections had gains between 0.0010 and 0.0117 bits per target. The reported counts use the registered rank cutoff. The ledger retains the signed effect size for each world.

The read-only replay reproduced the report byte for byte. An independent implementation regenerated the traces, recomputed all 103,950 exact rank comparisons, checked the preserved margins in each fold and driver group and the outward-rounded binomial bounds, and replayed the seeds for 1,188 draws on four fixed groups. This result applies to the two declared nulls, the observed driver, the fixed budget, and the planted effect. The raw archive is at `build/f08-dependence-calibration-validation-v1`. [Summary and digests](evidence/E01-F08-dependence-calibration-v1-summary.json)

A paired stress test degraded the driver measurement while holding the source and target tapes fixed. It found residual predictive association even at a 3.125% driver flip rate. [Driver measurement stress test](E01-F08-noisy-driver.md)
