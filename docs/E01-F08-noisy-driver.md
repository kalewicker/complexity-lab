# F08 sensitivity to driver measurement error

This stress test starts with 48 common-drive worlds from the registered F08 calibration. It keeps the source and target tapes fixed and flips only the recorded driver with probabilities 0, 1/32, 1/16, 1/8, 1/4, or 1/2. All error rates within a world use the same uniform tape, so higher rates add flips to the lower-rate cases. The zero-error cell reuses the published exact-driver rank after verifying the original trace and losses. [Stress protocol](../protocols/E01-F08-noisy-driver.json) · [Parent calibration](E01-F08-dependence-calibration.md)

The reference forecast and rank test still use 512 training snapshots, one guard, and 512 scored test targets. Every perturbed cell runs 99 source permutations stratified by the **recorded** driver and fold. Each draw refits on training. The report records signed gain, exact rank, realized flips at scored history positions, and paired transitions from zero error.

The synthetic generator has a latent fair bit that drives the source and next target through independent flips with probability 1/8. With an exact measurement, conditioning on that bit makes the two signals independent. A noisy measurement leaves some of that bit's information in the source, so the source can predict the target even when the simulator only uses a common driver. The protocol reports the analytic conditional mutual information between source and next target given the recorded driver. The lagged target is independent of these current variables in this fixture, so including it leaves the population benchmark unchanged.

The zero-error case is within the parent's calibrated null. Once the recorded driver is noisy, the source and next target are dependent conditional on it. The nominal cutoff then measures residual predictive association under the supplied driver. The stress panel reports descriptive counts on reused worlds.

## Readiness

```sh
python3 scripts/check_noisy_driver.py plan
python3 scripts/check_noisy_driver.py smoke --out build/f08-noisy-driver-smoke
python3 scripts/check_noisy_driver.py audit build/f08-noisy-driver-smoke
```

Smoke used two archived groups outside the stress roster. All 12 cells completed, including the two inherited exact-driver results. An independent implementation verified the nested driver changes, matching source and target tapes, analytic benchmark, and all 990 new permutations. The read-only replay reproduced the report byte for byte. A substituted trace became unresolved, and a missing case stayed in the paired denominator. Both Release tests passed. The parent calibration smoke report remained byte-identical after extracting the shared case writer. [Smoke evidence](evidence/E01-F08-noisy-driver-v1-smoke.json)

Run the reserved stress panel with `stress` in place of `smoke` and a fresh output directory. Its 288 cells include 48 inherited results and 240 new rank tests.
