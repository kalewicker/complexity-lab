# Context gain under training-budget and horizon ablation

The panel measures how the registered joint gain and excess-entropy gate behaves with less training data or a longer forecast horizon. It keeps the four binary generators, depth two, 0.020-bit state radius, 0.05-bit gain cutoff, 0.10-bit excess-entropy cutoff, and 10% unknown limit fixed. The ablation has 48 fresh worlds per stratum and six cells per world. [Ablation protocol](../protocols/E01-T09-context-budget-horizon.json) · [Parent calibration](E01-T09-context-gain-calibration.md)

Training uses the final 64, 256, or 1,024 labels before the original guard. The four-step cell uses a one-label guard and 512 test labels. The one-step cell uses a four-label guard and 509 test labels. With the scorer's horizon-specific warm-up, all cells score the same 501 labels starting at zero-based index 1,036 of the full sequence. The window boundaries are fixed before scoring.

The report retains all 48 worlds per cell and records positive, negative, unresolved, and unstarted outcomes. It compares paired status transitions from the 1,024-label reference within each horizon and from one to four steps within each training budget. Runtime is the median elapsed subprocess time for verified scores, including process and trace overhead. This panel is descriptive and uses separate seeds from the parent calibration.

## Four-step reference

The second-order plant gives next-one probabilities 73/256, 147/256, 151/256, and 141/256 at horizon four for the histories `00`, `01`, `10`, and `11`. These follow from the fourth power of its two-bit history transition matrix. Their mean binary entropy is 0.95389 bits per target. The four-step persistence reference matches with probability 9/16 and has population loss 0.98870. Thus the population gain against the best simple baseline is at most 0.03481 bits per target. The gate tests a gain of at least 0.05 bits, so four-step forecasts can have useful information and still fall below the cutoff.

## Readiness

```sh
python3 scripts/ablate_context_gain.py plan
python3 scripts/ablate_context_gain.py smoke --eval build/release/clab-eval --out build/context-budget-horizon-smoke
python3 scripts/ablate_context_gain.py audit build/context-budget-horizon-smoke
```

All 48 smoke scorer invocations completed. Both plants were positive with 256 and 1,024 training labels at horizon one, negative at those budgets at horizon four, and unresolved at 64 labels at either horizon. Independent checks decoded the nested traces, confirmed identical target indices, and verified that the audit rejected a receipt substituted from another budget. An empty ablation archive counted all 1,152 cells as unstarted. [Smoke evidence](evidence/E01-T09-context-budget-horizon-v1-smoke.json)

The `ablation` command takes the same `--eval` and `--out` arguments and requires a fresh directory. The reserved 192 worlds have a separate seed namespace.
