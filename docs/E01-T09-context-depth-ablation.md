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
