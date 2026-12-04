# Training-inferred families for joint motif confirmation

The paired calibration reproduced supplied-family confirmation when the family memberships were recoverable from the four training frames. Both arms used one dictionary fit per fold on identical 36-site traces. The learned arm inferred membership from the two maximal six-label runs of labels present in every training frame. It used the held-out frames to check only the unordered membership layout before evaluating order evidence. [Registered protocol](../protocols/E01-F10-F18-learned-families.json)

The generator independently chooses the training and held-out layouts. In each null family, the held-out order is uniform within its six sites and independent of its training order. Correct membership can therefore be recovered from training without using the order being tested. The held-out guard requires each inferred group to occupy the same contiguous, separated sites in all three test frames and to contain each member once. This requirement depends on occupancy and membership, so it preserves within-family order exchangeability under the registered generator. The three frames repeat one order. Shared checkpoints can repeat the same pair of training and test orders.

## Registered comparison

The smoke roster matched all 10 histories and all 50 grouping faults were rejected. The separate reserved roster repeated the five parent scenarios with fresh seeds. Plants had to confirm exactly the two target definitions. In a control, confirmation in both families counted as a false pair. Both arms used the same cutoff of 1/30 per support window and the same three-of-five history rule. All outcomes were retained in the fixed denominators. The ten one-sided bounds use tail error 1/200 per bound. Each plant stratum needed at least 228 detections and each control allowed at most 12 possible false pairs out of 240. [Result summary and digests](evidence/E01-F10-F18-learned-families-v1-summary.json)

| Scenario | Result per arm | One-sided bound |
|---|---:|---:|
| Independent null | 0/240 false pairs | ≤2.1835% |
| Shared one plant | 0/240 false pairs | ≤2.1835% |
| Two second-family plants | 1/240 false pairs | ≤3.0548% |
| Joint plants, independent folds | 240/240 detections | ≥97.8165% |
| Joint plants, shared folds | 240/240 detections | ≥97.8165% |

All 1,200 histories and 6,000 scores resolved. The arms agreed on every fold's supported definition and on every history's admission identities and checkpoints. In every fold, a separate diagnostic exchanged one training-inferred member in each direction and applied the held-out layout guard. All 6,000 injected faults failed the guard before any conditional tail was used.

In `two_second_plants-150`, the intended second motif had support at checkpoints 0 and 2. At checkpoints 3, 5 and 6, its family shared a training template and an independently drawn test template. Both templates happened to use `[11, 9, 7, 8, 12, 10]`. The frozen null nominee had a 1/720 tail in each of the shared folds and confirmed at checkpoint 6 in both arms. The intended second motif remained at two supports. The registered false-pair bound includes this outcome. [Recorded adverse history](evidence/E01-F10-F18-learned-families-v1-adverse.json)

## Profile decision

The result supports training-inferred family membership for this fixed synthetic layout and exchangeable null, including the tested dependent folds. The grouping fault probes one specific mixed-membership error. Other plausible groupings, layouts with variable membership, and temporal processes that break order exchangeability require separate evidence. The lifecycle extension remains a development candidate. [G1 candidate profile](G1-candidate-profile.md)

```sh
python3 -B scripts/calibrate_learned_families.py plan
python3 -B scripts/calibrate_learned_families.py run build/f10-f18-learned-families-v1 --evaluator build/release/clab-eval
python3 -B scripts/calibrate_learned_families.py audit build/f10-f18-learned-families-v1
```

The read-only audit regenerated every input, read every scorer receipt, and matched the archive's ledger and report. Both prior joint calibration reports also reproduced byte for byte after the shared reader change. The independent lifecycle checker and both Release tests passed.
