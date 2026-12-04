# G1 categorical motif calibration across three scales

All three observation scales passed the registered false-support and plant-detection gates. The 84-site fixture failed both development growth orderings in every group. The results support planted-pair detection at that scale and expose a blocker for the proposed blind growth comparison. [G1 candidate profile](G1-candidate-profile.md)

## Registered design

The candidate and the original conditional support protocol are pinned by digest. The panel reserves 200 fresh matched groups at each of 84, 168, and 336 sites. Each group has an early null, a repetition control, and a reverse-motif plant. Each trace has four training frames, one guard, and three held-out frames. Across scales, exactly two slots per frame are available to the second motif. The first motif occupies the other 10, 22, or 46 slots.

The calibration allows at most 10 possible false supports and requires at least 174 exact plant detections out of 200 per scale. The limits give a simultaneous one-sided false-support upper bound of at most 10% and sensitivity lower bound of at least 80%, with tail error 1/120 per bound. Unresolved or unstarted nulls count as possible false support and unresolved or unstarted plants count as misses. The two growth ordering counts are registered development diagnostics. [Protocol](../protocols/E01-G1-categorical-scale-calibration.json)

## Results

All 600 groups, 1,800 conditions, and 3,600 scores resolved. [Summary and digests](evidence/E01-G1-categorical-scale-calibration-v1-summary.json) · [Condition ledger](evidence/E01-G1-categorical-scale-calibration-v1-conditions.csv)

| Sites | False second support | Plant detected | Diversification ordering | Repetition ordering |
|---:|---:|---:|---:|---:|
| 84 | 0/200, upper bound 2.3654% | 200/200, lower bound 97.6346% | 0/200 | 0/200 |
| 168 | 3/200, upper bound 5.0535% | 200/200, lower bound 97.6346% | 197/200 | 197/200 |
| 336 | 3/200, upper bound 5.0535% | 200/200, lower bound 97.6346% | 197/200 | 197/200 |

At 168 and 336 sites, held-out coding gains alone favored a two-entry dictionary in 39 and 33 nulls. Six nulls passed the additional exact tail check. Each admitted a two-label definition. Those six admissions make the early dictionaries ineligible for both growth comparisons and stay in the ledger.

At 84 sites, the single-entry fit found the first motif in every early trace, with 30 held-out matches and a 197-bit definition. The two shuffled slots and twelve separator labels per test frame leave 24 residual symbols in each of three frames. At 32 bits per literal, the single-entry residual alone costs 2,304 bits, exceeding the 2,091-bit Huffman test code in every early trace. Placement and header costs add to that difference. Filling the probe slots with the reverse motif allows the two-entry code to cover them and admit the plant, while the early dictionary has zero supported definition bits. The blind comparisons require a supported first motif at the early endpoint. The current 84-site fixture and scorer cannot meet that requirement.

A blind registration needs a fresh development-validated small-scale recipe or scorer revision, with the new scope and readiness evidence stated explicitly. The visible development comparisons at 168 and 336 sites and the passed calibration gates are preliminary evidence. The critical invariants and blind comparison remain open. [G1 status](G1-status.md)

## Reproduction

The original smoke run exposed an incorrect first-motif slot count at 84 and 336 sites. The mapping was corrected before registration. All 27 corrected smoke conditions resolved. The shared layout refactor also reproduced the 1,050 original 168-site fixture files byte for byte.

```sh
python3 -B scripts/calibrate_g1_scales.py plan
python3 -B scripts/calibrate_g1_scales.py run build/g1-categorical-scales-v1 --evaluator build/release/clab-eval
python3 -B scripts/calibrate_g1_scales.py audit build/g1-categorical-scales-v1
```

The read-only audit reconstructed the ledger and report from traces and score receipts. A separate calculation checked the six confidence bounds and reproduced all 672 reported conditional tails by treating each fixed nominee as a contiguous block in the six-label permutation. Both Release tests passed.
