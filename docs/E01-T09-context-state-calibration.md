# Predictive-state threshold calibration

This protocol tests whether a fixed Jensen–Shannon threshold yields the expected number of occupied states with adequate held-out coverage. It fixes depth two and horizon one at one observation budget, with 1,024 training labels, one guard label, and 512 test labels. Each world is a one-site categorical trace, with 504 scored test targets after warm-up. [Registered protocol](../protocols/E01-T09-context-state-calibration.json) · [State diagnostic](E01-T09-context-states.md)

## Populations and decisions

Both populations start from a fair binary label. The IID process draws a fresh fair bit at every step. The sticky process flips its current bit with probability 1/8. In the sticky process, the last bit determines which of the two conditional distributions applies. The population criteria assess occupied-state counts and coverage. They leave per-context state identity, forecast-gain calibration, and baseline adjustment open.

- **IID pass.** Exactly one state receives held-out assignments, and at most 10% of scored targets are unknown.
- **Sticky pass.** Exactly two states receive held-out assignments, each with at least 20% of the known assignments, and at most 10% of scored targets are unknown.

Development uses 64 independently seeded worlds per population. All ten thresholds use the same development worlds. Select the smallest threshold with at least 61 IID passes and 58 sticky passes. If none qualifies, development ends without a threshold.

Validation uses 350 fresh worlds per population and the selected threshold and evaluator from the finalized development archive. The IID failure upper bound must be at most 10%, and the sticky success lower bound must be at least 80%. Each bound uses exact one-sided binomial tail error 1/40 for at least 95% simultaneous coverage. The count gates are at least 327 IID passes and 295 sticky passes. Missing, unresolved, and unstarted observations count against the relevant pass total. Seeds have separate namespaces for smoke, development, and validation.

## Readiness and execution

```sh
python3 scripts/calibrate_context_states.py plan
python3 scripts/calibrate_context_states.py smoke --eval build/release/clab-eval --out build/context-state-calibration-smoke
python3 scripts/calibrate_context_states.py audit build/context-state-calibration-smoke
```

All 40 smoke scores completed. At 20, 50, 100, and 200 millibits, both IID and both sticky worlds passed. At 500 millibits, both sticky worlds failed the occupied-state criterion. The audit reproduced the smoke report, rejected a modified entropy field, and refused to use smoke evidence to select a threshold. An audit of an empty validation roster recorded all 700 worlds as unstarted and failed the gates. [Smoke evidence](evidence/E01-T09-context-state-calibration-v1-smoke.json)

```sh
python3 scripts/calibrate_context_states.py development --eval build/release/clab-eval --out build/context-state-calibration-development-v1
python3 scripts/calibrate_context_states.py validation --development build/context-state-calibration-development-v1 --out build/context-state-calibration-validation-v1
```

Validation checks the finalized development report against its receipts and binds its manifest to the development report and evaluator digests. Use `audit VALIDATION_ARCHIVE --development DEVELOPMENT_ARCHIVE` for read-only reconciliation.

## Registered development results

The panel ran from registration commit `a4e78e1c303933f7abc72db89592ecaeb8c83fa5` on macOS arm64. All 1,280 scores across 128 development worlds completed. The smallest qualifying threshold was **20 millibits (0.020 bits)**. [Development ledger](evidence/E01-T09-context-state-calibration-v1-development.csv)

| Threshold (millibits) | IID passes / 64 | Sticky passes / 64 |
|---:|---:|---:|
| 0 | 0 | 0 |
| 1 | 21 | 19 |
| 2 | 44 | 29 |
| 5 | 59 | 46 |
| 10 | 64 | 55 |
| 20 | 64 | 64 |
| 50 | 64 | 64 |
| 100 | 64 | 64 |
| 200 | 64 | 64 |
| 500 | 64 | 10 |

## Registered validation results

All 700 fresh worlds completed at the frozen 20-millibit threshold. Both validation gates passed.

| Population | Passes | Observed rate | Registered one-sided bound |
|---|---:|---:|---:|
| IID | 350 / 350 | 0% failure | Failure upper bound 1.0485% |
| Sticky | 347 / 350 | 99.1429% success | Success lower bound 97.5156% |

Every target in all 700 worlds had a known assignment. The three sticky failures, worlds 040, 223, and 341, each occupied three states instead of two. Their smallest states received 25, 33, and 27 of 504 targets, respectively. [Validation ledger](evidence/E01-T09-context-state-calibration-v1-validation.csv)

The read-only audits reproduced both registered reports. An independent implementation regenerated the sequences, reconstructed every training cluster and held-out occupancy, and reproduced the threshold choice, the gate decisions, and the outward-rounded exact bounds. Raw archives are at `build/context-state-calibration-development-v1` and `build/context-state-calibration-validation-v1`. [Machine-readable summary and digests](evidence/E01-T09-context-state-calibration-v1-summary.json)

The validation supports the 0.020-bit threshold for occupied-state count and coverage under these two binary processes, at depth two, horizon one, and the registered observation budget. Context identity, other horizons, and other budgets remain open. Baseline adjustment is available as an engineering diagnostic and still requires predictive-gain calibration. [Baseline adjustment](E01-T09-context-baseline-adjustment.md)
