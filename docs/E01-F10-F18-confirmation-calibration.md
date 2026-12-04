# History-level motif confirmation calibration

The extractor-linked fixture missed four planted windows at the registered rank cutoff. Three of those were distinct folds, and the fourth was an exact alias rescored with a new draw seed. With only three distinct opportunities before the confirmation deadline, a single missed window could delay confirmation past a known absence. This follow-up keeps the same per-window cutoff and requires three distinct supporting folds spanning at least two checkpoints. It gives each history five scheduled opportunities. [Extractor-linked result](E01-F10-F18-extractor-history.md) · [Calibration protocol](../protocols/E01-F10-F18-confirmation-calibration.json)

Each history scores checkpoints 0, 2, 3, 5, and 6. Checkpoint 1 reuses the checked decision for checkpoint 0 after verifying that their scored folds match. It changes the run ID and guard labels and launches no new permutation test. Checkpoint 4 is an observation gap. Each scored fold uses a 6/1/3 split over 12 sites with 99 shared-site permutations, a rank cutoff of 0.05, positive charged held-out gain, and verified placements.

The history is the sampling unit. Each of four populations supplies 240 fresh histories.

| Population | Fold schedule | Counted event |
|---|---|---|
| Independent shuffled order | A fresh uniform site order at each scored checkpoint | Any motif confirms |
| Shared shuffled order | One uniform layout reused across the five folds, with distinct nuisance labels | Any motif confirms |
| Two plants | Ordered plants at checkpoints 0 and 2, then three independently shuffled folds | Any motif confirms |
| Persistent plant | An ordered plant at each scored checkpoint | Exactly the target motif confirms |

The primary endpoint is confirmation by the fifth scored checkpoint. Confirmation by the third scored checkpoint is reported on the same histories to show the cost and benefit of the extra observations. Each control must have at most 13 possible false confirmations, and the plant population must have at least 227 detections. These counts impose a simultaneous 95% confidence requirement of at most 10% false confirmation in each control and at least 90% sensitivity in plants, using four one-sided exact binomial bounds. An unresolved or unstarted history counts as a possible false confirmation in a control and a miss in the plant population. The gap is a scheduled unknown observation.

```sh
python3 scripts/calibrate_confirmation.py plan
python3 scripts/calibrate_confirmation.py smoke build/f10-f18-confirmation-smoke --evaluator build/release/clab-eval
python3 scripts/calibrate_confirmation.py run build/f10-f18-confirmation-v1 --evaluator build/release/clab-eval
python3 scripts/calibrate_confirmation.py audit build/f10-f18-confirmation-v1
```

The smoke roster exercises five scores, one alias, and one gap in each of eight histories. The run roster reserves 4,800 scores and 475,200 permutation draws. Each scheduled score uses one attempt. The calibration concerns confirmation for these generators at one observation budget. Loss, retirement, reuse, and retention rates need their own history-level checks.

## Calibration result

The panel failed its simultaneous gate because the shared-order control produced 15 false confirmations. The registered limit was 13. All 960 histories resolved. [Run and audit summary](evidence/E01-F10-F18-confirmation-calibration-v1-summary.json) · [Per-history ledger](evidence/E01-F10-F18-confirmation-calibration-v1-histories.jsonl)

| Population | Confirmations by fifth window | One-sided rate bound | Gate |
|---|---:|---:|---|
| Independent shuffled order | 0/240 false | ≤1.81% | Pass |
| Shared shuffled order | 15/240 false | ≤10.69% | Fail |
| Two plants | 1/240 false | ≤2.63% | Pass |
| Persistent plant | 240/240 correct | ≥98.19% | Pass |

The extra two opportunities increased plant detections from 229 to 240. In the shared-order control they increased false confirmations from 12 to 15. Twelve of the 15 confirmed shared-order motifs passed the rank cutoff in all five distinct folds. The other three passed in three or four. All were ordered tuples of three or four persistent categorical labels. In the two-plant control, one shuffled fold supplied a third support for the target after both planted folds supported it.

The shared-order generator holds the layout fixed while changing nuisance labels between scored folds. Consequently, distinct fold bytes can carry repeated evidence of the same arrangement even when exact aliases contribute zero new support. The result leaves confirmation under shared layouts unqualified. A subsequent calibration needs a history-level null or a support rule that accounts for those shared layouts.

The read-only audit reproduced the failed report byte for byte. A separate scan of the archived traces and receipts rederived all 960 histories, 4,800 ranks, and four confidence bounds. It verified 12,039 placements and 960 aliased folds. Both Release tests passed.

The follow-up calibrates a Bonferroni partial-conjunction test for dependent window ranks and includes both shared-layout controls and shared-layout plants. [Dependence-aware calibration](E01-F10-F18-dependent-confirmation-calibration.md)
