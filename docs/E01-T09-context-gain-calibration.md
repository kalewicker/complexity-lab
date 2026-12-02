# Joint predictive-gain and excess-entropy calibration

This protocol tests a fixed gate based on the categorical context adjustment report. It uses a depth-two, horizon-one binary forecast, the previously selected 20-millibit state radius, and 1,024 training snapshots, one guard, and 512 test snapshots. Each world scores 504 targets after warm-up. A positive call requires all three conditions. [Protocol](../protocols/E01-T09-context-gain-calibration.json) · [Baseline adjustment](E01-T09-context-baseline-adjustment.md)

- Forecast gain over the lowest-loss simple baseline is at least 0.05 bits per target.
- Excess state entropy is at least 0.10 bits.
- At most 10% of targets have unknown context assignments.

## Populations

| Population | Generator | Role |
|---|---|---|
| IID | Independent fair bits | No lag dependence |
| Sticky | Fair initial bit with flip probability 1/8 per step | Persistence accounts for the dependence |
| Periodic | Repeated `0001` with a random rotation and complement | A periodic baseline can win despite positive excess entropy |
| Second order | Next-one probabilities 1/8, 5/8, 7/8, and 3/8 for histories `00`, `01`, `10`, and `11` | Dependence on the joint history |

The second-order generator starts with two independent fair bits. The histories then have equal stationary mass, since the two probabilities of a one for each fixed last bit sum to one. The exact conditional loss is 0.7490 bits per target. The best lag-match baselines up to lag eight are lags two and three, which have match probability 5/8 and loss 0.9544 bits per target. The resulting asymptotic gain of about 0.2054 bits per target motivates the fixed 0.05-bit gate. The state radius and both thresholds stay fixed throughout this panel.

## Decision and readiness

Validation reserves 200 independent worlds per population. Each null stratum must have a false-positive upper bound at most 10%. The plant must have a sensitivity lower bound at least 80%. The four one-sided exact binomial bounds each use tail error 1/80, giving at least 95% simultaneous coverage. Each null passes with at most 10 possible false positives, and the plant passes with at least 173 detections. Unresolved, inadequately covered, and unstarted null worlds count as possible false positives. The same outcomes count as missed detections in the plant.

```sh
python3 scripts/calibrate_context_gain.py plan
python3 scripts/calibrate_context_gain.py smoke --eval build/release/clab-eval --out build/context-gain-calibration-smoke
python3 scripts/calibrate_context_gain.py audit build/context-gain-calibration-smoke
```

All eight smoke worlds completed. Every null was negative, and both plants were positive. The periodic controls had 0.1887 bits of excess entropy and negative forecast gain. The plants gained 0.2053 and 0.2501 bits per target and had 0.3941 and 0.4780 bits of excess. Independent checks decoded and regenerated the smoke labels, reproduced the decisions, rejected a tampered gain, and classified all 800 slots in a separate empty roster as unstarted. The real validation roster has a separate seed namespace and remains unstarted. [Smoke evidence](evidence/E01-T09-context-gain-calibration-v1-smoke.json)

The `validation` command takes the same `--eval` and `--out` arguments and requires a fresh output directory. The archive captures the evaluator, immutable roster, input traces, and receipts. The scope is this fixed gate for the registered synthetic processes, horizon, depth, and observation budget.
