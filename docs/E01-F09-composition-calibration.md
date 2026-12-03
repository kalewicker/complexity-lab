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
