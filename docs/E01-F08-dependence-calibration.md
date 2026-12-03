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
