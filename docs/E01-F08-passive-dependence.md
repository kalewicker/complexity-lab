# F08 held-out dependence with a measured driver

This E01a fixture implements a binary reference for passive conditional predictive gain. Each categorical trace records source, target, and driver at three fixed sites. The reference compares the held-out loss for predicting the next target from the current target and driver with the loss when the current source is also available. A second comparison omits the driver from both predictors. Each fit uses binary counts with a half-count per outcome and freezes before testing. [Registered protocol](../protocols/E01-F08-passive-dependence.json)

Every group shares the exact same target tape. The coupled and common-drive conditions also share the exact same source tape. To construct the matched pair, each fair latent bit produces the current source and next target through separate flips of probability 1/8. The common-drive condition records that latent bit as the driver. The coupled condition uses an independent driver, so its observed source and target have the distribution of a noisy lagged copy with flip probability 7/32. The independent condition uses an independent source and driver. All three sources and all three drivers have fair IID marginals.

In the population, the coupled condition has about 0.2421 bits per target of incremental predictive information. The common-drive condition has the same value when the driver is omitted and zero when it is measured. The independent condition has zero in either comparison. The coupled and common-drive observations without the driver are identical in each group.

The three training scales use the final 512, 2,048, or 4,096 snapshots before a common one-snapshot guard. The first test snapshot supplies the initial history, and all scales predict the same 512 targets beginning at zero-based index 4,098. An unseen history uses a uniform prediction and remains in the report. The development roster fixes 20 groups and 180 cells. At each scale the gain cutoff is 0.05 bits per target. The checks require at least 18 coupled groups and at most one group in either control to clear it with the driver included. At least 18 common-drive groups must clear it when the driver is omitted. Complete cells and exact equality of paired driver-blind losses are required.

## Readiness

```sh
python3 scripts/check_module_dependence.py plan
python3 scripts/check_module_dependence.py smoke --out build/f08-passive-dependence-smoke
python3 scripts/check_module_dependence.py audit build/f08-passive-dependence-smoke
```

All 18 smoke cells completed. Both coupled cases cleared the conditioned cutoff and both controls stayed below it at all three scales. The read-only audit reproduced the report byte for byte, rejected a substituted trace, and retained a missing trace in the denominator. Changing the guard preserved the scores. An independent calculation verified the generators, matched targets, and all 72 model losses. Both Release tests passed. [Smoke evidence](evidence/E01-F08-passive-dependence-v1-smoke.json)

Use `development` in place of `smoke` with a fresh output directory for the reserved roster. This fixture tests a supplied driver and fixed binary modules. It provides development evidence for the reference forecast, with population calibration and blind evaluation as separate stages.

## Development results

The panel ran from registration commit `87f18b047b380a6ca47f939e395555d87e1a30d0`. All 180 cells completed and every registered check passed. Each count below is out of 20 groups. [Per-cell ledger](evidence/E01-F08-passive-dependence-v1-cells.jsonl)

| Training snapshots | Coupled above cutoff with driver | Common drive above cutoff without driver | Common drive above cutoff with driver | Independent above cutoff with driver |
|---:|---:|---:|---:|---:|
| 512 | 20 | 20 | 0 | 0 |
| 2,048 | 20 | 20 | 0 | 0 |
| 4,096 | 20 | 20 | 0 | 0 |

The coupled and common-drive pairs had exactly equal driver-blind losses at every scale. With 4,096 training snapshots, their shared median gain without the driver was 0.2398 bits per target. Including the driver left a median gain of 0.2412 bits in the coupled condition and reduced the common-drive median to −0.0006 bits. Every scored history appeared in training in all four models on all three scales.

The read-only replay reproduced the report byte for byte. An independent implementation regenerated the 60 traces, checked matching and the training and test windows, and reproduced all 720 held-out model losses and the registered decisions. The raw archive is at `build/f08-passive-dependence-development-v1`. The result is specific to the declared binary generators, one-step horizon, and observed driver. [Summary and digests](evidence/E01-F08-passive-dependence-v1-summary.json)

An E01c follow-up calibrated a driver-conditional permutation test at the 512-snapshot training scale using 350 fresh worlds per population. Both null error limits and the sensitivity criterion passed. [Conditional permutation calibration](E01-F08-dependence-calibration.md)
