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

All eight smoke worlds completed. Every null was negative, and both plants were positive. The periodic controls had 0.1887 bits of excess entropy and negative forecast gain. The plants gained 0.2053 and 0.2501 bits per target and had 0.3941 and 0.4780 bits of excess. Independent checks decoded and regenerated the smoke labels, reproduced the decisions, rejected a tampered gain, and classified all 800 slots in a separate empty roster as unstarted. The validation roster used a separate seed namespace. [Smoke evidence](evidence/E01-T09-context-gain-calibration-v1-smoke.json)

The `validation` command takes the same `--eval` and `--out` arguments and requires a fresh output directory. The archive captures the evaluator, immutable roster, input traces, and receipts. The scope is this fixed gate for the registered synthetic processes, horizon, depth, and observation budget.

## Registered validation results

The panel ran once from registration commit `91e04c237abf4c0f08b48165a4c8bde683fc5081` on the macOS arm64 release evaluator. All 800 worlds completed with no unresolved or unstarted results. Every target had a known assignment. All four gates passed.

| Population | Positive calls | Registered one-sided bound |
|---|---:|---:|
| IID | 0 / 200 | False-positive upper bound 2.1672% |
| Sticky | 0 / 200 | False-positive upper bound 2.1672% |
| Periodic | 0 / 200 | False-positive upper bound 2.1672% |
| Second order | 200 / 200 | Sensitivity lower bound 97.8328% |

Every periodic control had 0.1887 bits of excess entropy, above the 0.10-bit criterion, and lost about 0.5007 bits per target against its periodic baseline. The second-order plant gained 0.1222–0.2659 bits per target across worlds and had at least 0.2479 bits of excess entropy. [Per-world validation ledger](evidence/E01-T09-context-gain-calibration-v1-validation.csv)

The read-only audit reproduced the runner report byte for byte. A separate implementation checked the seed roster and decoded labels, rebuilt the predictor and training clusters, reconciled forecast losses and entropy on matched known targets, and reproduced the joint calls and all four outward-rounded exact bounds. The raw archive is at `build/context-gain-calibration-validation-v1`. [Machine-readable summary and digests](evidence/E01-T09-context-gain-calibration-v1-summary.json)

This validates the joint gate for the four declared binary populations at one budget, one horizon, and one context depth. A later matched ablation found a coverage limit at 64 training labels and substantially fewer detections at horizon four. Other effect sizes and independent confirmation at other budgets and horizons remain open. [Budget and horizon ablation](E01-T09-context-budget-horizon.md) · [G1 status](G1-status.md)
