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

## Registered ablation results

The panel ran once from registration commit `ce58bdb873afe4881ec49c2abdb5abe9a156ae3c` using the macOS arm64 release evaluator. All 1,152 scorer invocations completed. Each result below has 48 worlds per population. [Per-cell ledger](evidence/E01-T09-context-budget-horizon-v1-cells.csv)

| Training labels | Horizon | IID, sticky, and periodic controls | Second-order plant |
|---:|---:|---|---|
| 64 | 1 | 48 unresolved in each stratum | 48 unresolved |
| 64 | 4 | 48 unresolved in each stratum | 48 unresolved |
| 256 | 1 | 48 negative in each stratum | 46 positive, 2 negative |
| 256 | 4 | 48 negative in each stratum | 3 positive, 45 negative |
| 1,024 | 1 | 48 negative in each stratum | 48 positive |
| 1,024 | 4 | 48 negative in each stratum | 5 positive, 43 negative |

All 384 cells at the 64-label budget exceeded the unknown-target limit. With 64 training labels, either horizon supplies fewer than 64 one-symbol context pairs. At most one of the two one-symbol suffixes can meet the 32-occurrence support minimum. A longer supported suffix must end in a supported one-symbol suffix. This restricts coverage before the gain test.

At 1,024 training labels, changing only the horizon converted 43 of 48 plants from positive to negative. Forty fell below the gain cutoff. At 256 labels, 43 of the 46 one-step positives became negative at four steps. These are paired descriptive counts. Median subprocess times across the 24 stratum and window cells ranged from about 3.0 to 3.9 ms, including trace reads and process overhead.

The read-only audit reproduced the runner report byte for byte. A separate implementation regenerated the sequences, verified the common targets and training suffixes, and reconstructed the losses, entropy, calls, and paired transitions. In four IID cells the program selected a longer lag from mathematically tied fits because of floating-point rounding. IID and persistence alone already kept the gain below the cutoff in all four cells, so the tie could not change a call. The raw archive is at `build/context-budget-horizon-ablation-v1`. [Summary and digests](evidence/E01-T09-context-budget-horizon-v1-summary.json)
