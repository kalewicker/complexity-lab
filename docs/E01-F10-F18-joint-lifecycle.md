# Lifecycle tracking after joint motif confirmation

This panel starts with the mixed-trace joint scorer, then tracks the exact definitions it confirmed in later mixed traces. It combines the two paths under a single v2 history scope. Each definition's identity, original confirmation checkpoint, and 197-bit definition cost carry forward into the probe phase. [Joint confirmation calibration](E01-F10-F18-joint-confirmation.md) · [Multi-motif lifecycle calibration](E01-F10-F18-multi-motif-lifecycle.md) · [Registered protocol](../protocols/E01-F10-F18-joint-lifecycle.json)

## Admission and observation

The five prefix folds use the registered 4/1/3 split over 36 sites. The scorer learns both nominees from the same training frames and uses the declared role families for the held-out order test. At checkpoint 6 the replay freezes eligibility to the definitions that actually confirmed. The later probe adapter reads exact labels through `clab-inspect` and scans only those definitions. Repeated presence in this phase can establish reuse of a previously confirmed definition. Later probes cannot add a new definition to the archive.

Probe folds use the same observation budget. Full held-out presence supports the known pattern. No match is a checked absence. Mixed occupancy, a gap, and a short split leave coverage unknown for the relevant motif. The content-based alias check spans both phases. Copying held-out frames from a prefix or probe fold gives unknown coverage even if the run ID, training labels, and guard labels change. This policy treats identical content conservatively when independent observation dates cannot be established from the fixture.

## Fixed calibration panel

| Population | Registered result |
|---|---|
| Crossed gaps | Confirm both definitions. Advance a covered motif's lifecycle when the other has mixed evidence. |
| Prefix copy | Confirm both on shared layouts and retire both. Copies from admission and from an earlier probe earn no reuse. Later fresh returns reuse the original definitions. |
| Whole gaps | Confirm both; leave whole gaps and short splits unknown. Use later exact absence to tighten lagged bounds. |
| Late unadmitted motif | Confirm A only under the shared one-plant prefix. Later copies and fresh appearances of B leave its archive and lifecycle unchanged. |
| Late candidate | Confirm A only, with two supported B folds in the prefix. Later fresh appearances of B do not supply a third confirmation support. |

Each population reserves 240 histories. A correct history must admit exactly the registered target set by checkpoint 6 and pass every probe check for evidence, state, event, identity, active bounds, and archived bits. Lag-two retention bounds are checked from checkpoint 9, where both endpoints lie in the probe phase. The gate is at least 227 correct histories per population. Five one-sided exact binomial bounds give simultaneous 95% coverage for a 90% correct-history floor. Prefix misses, unexpected admissions, incorrect probes, and unresolved or unstarted histories all count against the fixed denominators.

The panel reserves 6,000 prefix scores and 8,160 probe inspections. Each scheduled operation gets one attempt. The 240 registered gaps are unknown observations.

```sh
python3 scripts/calibrate_joint_lifecycle.py plan
python3 scripts/calibrate_joint_lifecycle.py smoke build/f10-f18-joint-lifecycle-smoke --evaluator build/release/clab-eval --inspector build/release/clab-inspect
python3 scripts/calibrate_joint_lifecycle.py run build/f10-f18-joint-lifecycle-v1 --evaluator build/release/clab-eval --inspector build/release/clab-inspect
python3 scripts/calibrate_joint_lifecycle.py audit build/f10-f18-joint-lifecycle-v1
python3 scripts/motif_history.py build/f10-f18-joint-lifecycle-v1/prefix_copy-000/windows.jsonl
```

The separate smoke roster matched all 10 histories and 70 probe checkpoints. The fixtures use separate CLTR files for individual folds and bind them to the history scope in the archive. Learned family membership and fresh observation identity in external traces require further validation.
