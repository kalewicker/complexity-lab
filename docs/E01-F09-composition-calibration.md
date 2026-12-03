# Calibrating learned composition against shuffled streams

The F09 learner found positive held-out savings in 57 of 60 shuffled development controls. This E01c follow-up calibrates its whole-chain statistic against the same shuffle mechanism at the smallest registered scale of 16 tiles per split. Each of 350 fresh groups supplies a depth-four plant and an independently shuffled control with the same frozen alphabet and per-fold histograms. [Registered protocol](../protocols/E01-F09-composition-calibration.json) · [Development results](E01-F09-learned-composition.md)

Each of 99 draws independently permutes the order of the training and held-out leaf tokens. The learner reruns discovery and fitting on the shuffled training fold with the same three-rule cap, then scores the shuffled held-out fold. The statistic is the total charged held-out savings of the supported prefix. The comparison uses exact integer bit costs. The rank is one plus the number of draws with a gain at least as large as observed, divided by 100. A world rejects at a rank of at most 1/20.

Under the shuffled generator, each observed fold is exchangeable conditional on its histogram. Conditioning on both histograms fixes the abundance of each leaf while varying the observed order. The procedure calibrates a whole-chain decision against this exchangeable null. Per-level support, stronger temporal nulls, and inference with a different leaf baseline require separate evidence.

Two one-sided exact binomial bounds with tail error 1/40 give at least 95% simultaneous coverage. The false-positive upper bound must be at most 10%, allowing at most 23 possible false positives out of 350. The sensitivity lower bound must be at least 80%, requiring at least 295 detections. Unresolved or unstarted nulls count as possible false positives. Unresolved or unstarted plants count as misses.

## Readiness

```sh
python3 scripts/calibrate_composition.py plan
python3 scripts/calibrate_composition.py smoke --out build/f09-composition-calibration-smoke
python3 scripts/calibrate_composition.py audit build/f09-composition-calibration-smoke
```

All four smoke worlds and 396 permutations completed. Both plants ranked 1/100. The shuffled worlds ranked 73/100 and 100/100. The latter had zero observed gain and every draw counted toward its tail. The read-only audit matched the report byte for byte. A shortened draw array became unresolved, and a missing case remained in the denominator. Both Release tests passed. [Smoke evidence](evidence/E01-F09-composition-calibration-v1-smoke.json)

Use `validation` in place of `smoke` with a fresh output directory for the reserved roster.

## Registered results

All 700 worlds and 69,300 permutation refits completed from registration commit `cc67fb307a7a04afc03985a9766a1fa26723383c`. Both registered population criteria passed. [Per-world ledger](evidence/E01-F09-composition-calibration-v1-worlds.jsonl)

| Population | Positive observed gain | Permutation rejections | Simultaneous bound |
|---|---:|---:|---|
| Shuffled controls | 233 / 350 | 9 / 350 | False-positive upper bound 4.8251% |
| Depth-four plants | 350 / 350 | 350 / 350 | Sensitivity lower bound 98.9515% |

Every plant saved 283 bits after charging the rules and ranked 1/100. In the shuffled population, the median saving was 2 bits and the maximum was 44. The rank detects gain unusual under the shuffle at this budget, with the same fixed-width leaf code used for the observed and surrogate fits. The calibration concerns the whole learned chain at this planted effect and these fold histograms.

The read-only replay reproduced the report byte for byte. An independent implementation rebuilt all 700 observed fits and 69,300 archived rank comparisons, verified the exact binomial bounds, and independently refitted 792 seeded draws from four registered groups. The raw archive is at `build/f09-composition-calibration-validation-v1`. [Summary and digests](evidence/E01-F09-composition-calibration-v1-summary.json)
