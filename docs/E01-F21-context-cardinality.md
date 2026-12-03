# F21 high-cardinality context development fixture

This E01a fixture measures how an unchanged depth-two context scorer handles incidental labels. It uses the parent IID and second-order binary generators. The latter starts from a uniform two-bit history and has next-one probabilities `1/8, 5/8, 7/8, 3/8` for histories `00, 01, 10, 11`. Each world also has an independent tape of aliases sampled uniformly from 0 through 15. At alphabet size A, the observed label is `bit + 2 × (alias mod (A / 2))`. The labels are nested across sizes, and their parity always recovers the original bit. [F21 protocol](../protocols/E01-F21-context-cardinality.json) · [Parent calibration](E01-T09-context-gain-calibration.md)

Each world supplies the same training, guard, and test observations at all four alphabet sizes. The three high-cardinality scales are 8, 16, and 32 labels, with the binary tape as a paired reference. Each cell uses 4,096 training snapshots, one guard, and 512 test snapshots. It scores 504 targets starting at zero-based index 4,105. The forecast horizon is one, the maximum depth is two, and a suffix needs 32 training examples. The frozen gate requires gain of at least 0.05 bits per target, excess occupancy entropy of at least 0.10 bits at a 0.020-bit state radius, and at most 10% unknown targets.

Both generators give uniform two-bit histories in the population. Adding independent aliases leaves each possible fine-label history with probability 1/A². At the chosen training budget, the expected counts per length-two history at sizes 8, 16, and 32 are about 64, 16, and 4. One-label backoff can preserve assignment coverage after the relevant length-two histories become too sparse. The report records actual depth use, gain changes, and paired calls.

The development roster contains seeds indexed 0 through 19 in two strata, for 40 worlds and 160 cells. It uses a different seed namespace from smoke. Calls and coverage are descriptive development evidence at this budget.

## Readiness

```sh
python3 scripts/check_context_cardinality.py plan
python3 scripts/check_context_cardinality.py smoke --eval build/release/clab-eval --out build/f21-context-cardinality-smoke
python3 scripts/check_context_cardinality.py audit build/f21-context-cardinality-smoke
```

All 16 smoke cells completed. Both plants passed with 2 and 8 labels and failed with 16 and 32. All eight IID scores were negative. At the two larger alphabets, all smoke targets backed off to a supported one-label suffix. The read-only audit reproduced the report byte for byte, rejected a receipt copied from another alphabet, and preserved an unstarted cell in the denominator. An independent implementation reconstructed the sequences, checked their nested labels, and reproduced all 16 forecasts and calls. Both Release tests passed. The binary calibration smoke report was byte-identical after sharing the scorer invocation code, and the earlier depth smoke scores matched apart from subprocess timings. [Smoke evidence](evidence/E01-F21-context-cardinality-v1-smoke.json)

Run the reserved panel with `development` in place of `smoke` and a fresh output directory.

## Development results

The reserved panel ran once from registration commit `bceaaa20c45bc10e6c1a69349d11af2bee013495` using the macOS arm64 Release evaluator. All 160 cells completed. Each stratum contributed 20 worlds and 10,080 scored targets at each alphabet size. [Per-cell ledger](evidence/E01-F21-context-cardinality-v1-cells.jsonl)

| Alphabet size | Positive IID worlds | Positive plant worlds | Plant targets using two-label history | Median plant gain (bits per target) |
|---:|---:|---:|---:|---:|
| 2 | 0 / 20 | 20 / 20 | 10,080 / 10,080 | +0.2045 |
| 8 | 0 / 20 | 20 / 20 | 10,080 / 10,080 | +0.1621 |
| 16 | 0 / 20 | 0 / 20 | 5 / 10,080 | −0.0504 |
| 32 | 0 / 20 | 0 / 20 | 0 / 10,080 | −0.1684 |

Every scored target had a supported suffix at all four alphabet sizes. At 16 labels, all but five plant targets used one-label history, as did every target at 32 labels. A single previous label leaves the next bit equiprobable in the planted process. The two-label signal was still present in the input, but one-label backoff could not recover it. Total assignment coverage therefore missed a sensitivity failure visible in the depth counts.

All IID scores were negative. At eight labels, every IID target used a two-label suffix and the median gain was −0.0823 bits per target, compared with −0.0009 at the binary reference. These are held-out development results for the declared generators and budget.

The read-only audit reproduced the report byte for byte. An independent implementation regenerated both tapes, verified the nested labels and matched windows, and reproduced the 160 forecasts, losses, state tables, depth counts, and calls. The raw archive is at `build/f21-context-cardinality-development-v1`. [Summary and digests](evidence/E01-F21-context-cardinality-v1-summary.json)

A paired follow-up recovered held-out forecast gain by pooling histories with the known signal-bit map while keeping all targets at their original alphabet size. Equally coarse pooling by an incidental alias bit stayed below the gain cutoff. [History pooling diagnosis](E01-F21-history-pooling.md)
