# Context gain across suffix depths

This matched ablation measures how the joint gain and excess-entropy gate responds to maximum context depths of 0, 1, 2, 4, and 8. Each world supplies one binary sequence to all five cells. Every cell uses 1,024 training labels, a four-label guard, 509 test labels, and a one-step horizon. They score the same 501 targets starting at zero-based index 1,036. [Depth protocol](../protocols/E01-T09-context-depth-ablation.json) · [Training-budget and horizon ablation](E01-T09-context-budget-horizon.md)

The IID, sticky, periodic, and second-order generators and gate come from the parent calibration. A context needs 32 training occurrences, the state radius is 0.020 bits, and a positive call requires at least 0.05 bits of gain per target and 0.10 bits of excess entropy with at most 10% unknown targets. Depth zero uses the IID fallback for every target and has no assigned states, so the gate reports it as unresolved. In the stationary second-order plant, conditioning on a single previous bit gives a next-one probability of one half for either value of that bit. Two-bit histories carry the planted dependence. [Parent calibration](E01-T09-context-gain-calibration.md)

The reserved panel has 48 fresh worlds per stratum, for 192 worlds and 960 cells. It reports four outcomes (positive, negative, unresolved, and unstarted), paired transitions from depth two, and counts of the suffix lengths actually used, including IID fallback at length zero. Median subprocess time includes process startup and trace reads. The panel is descriptive and leaves the parent calibration and registered depth unchanged.

## Readiness

```sh
python3 scripts/ablate_context_gain.py --panel depth plan
python3 scripts/ablate_context_gain.py --panel depth smoke --eval build/release/clab-eval --out build/context-depth-ablation-smoke
python3 scripts/ablate_context_gain.py --panel depth audit build/context-depth-ablation-smoke
```

All 40 smoke scorer invocations completed. Both plants were negative at depth one and positive at depths two, four, and eight. All eight depth-zero cells were unresolved. The read-only audit matched the runner report byte for byte and rejected a receipt substituted from a different depth on the same trace. The release tests passed and the shared runner reproduced the earlier budget and horizon report byte for byte. [Smoke evidence](evidence/E01-T09-context-depth-ablation-v1-smoke.json)

The reserved panel uses the `ablation` command with the same `--eval` and `--out` arguments. The archive directory must be fresh. Smoke and ablation seeds use separate namespaces.

## Registered results

The panel ran once from registration commit `91ba2cb7b61882b708095b72dbece8551cf8bad0` with the macOS arm64 release evaluator. All 960 scorer invocations completed. Each stratum had 48 worlds at every cap. [Per-cell ledger](evidence/E01-T09-context-depth-ablation-v1-cells.jsonl)

| Depth cap | IID, sticky, and periodic controls | Second-order plant | Plant median gain (bits per target) |
|---:|---|---|---:|
| 0 | 48 unresolved in each stratum | 48 unresolved | −0.0424 |
| 1 | 48 negative in each stratum | 48 negative | −0.0480 |
| 2 | 48 negative in each stratum | 48 positive | 0.2040 |
| 4 | 48 negative in each stratum | 48 positive | 0.2006 |
| 8 | 48 negative in each stratum | 48 positive | 0.1935 |

All 48 plants switched from negative to positive between caps one and two. The deeper caps left all calls unchanged. Relative to the same worlds at cap two, gain increased in 11 of 48 plants at cap four and 4 of 48 at cap eight. Median paired changes were −0.0033 and −0.0077 bits per target, respectively.

At cap eight, the scorer used an eight-symbol suffix for 3,668 of the 24,048 plant targets (15.3%). It used that length for 46.7% of sticky targets and all periodic targets. IID forecasts used suffix lengths four through six. Every target at each nonzero cap had a supported suffix. These counts reflect the 32-occurrence minimum and the shorter suffixes available when a longer one lacks support.

Median elapsed subprocess times across the 20 stratum and depth cells ranged from 3.44 to 4.25 ms. The read-only audit reproduced the runner report byte for byte. An independent implementation regenerated the traces and reconstructed the forecasts, losses, state counts, suffix counts, gate calls, timing medians, and paired transitions. The raw archive is at `build/context-depth-ablation-v1`. The comparison applies to the fixed binary generators, one-step horizon, and 1,024-label training window. [Summary and digests](evidence/E01-T09-context-depth-ablation-v1-summary.json)
