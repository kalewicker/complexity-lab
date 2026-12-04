# G1 small-scale fixture repair

The 126-site development fixture passed all three registered gates. The early single-motif code beat Huffman in every group, and 199 of 200 groups passed both growth comparisons. This supports using 126 sites as the small scale in the candidate profile. [Registered scale amendment](../protocols/E01-G1-small-scale-repair.json) · [Original 84-site result](E01-G1-categorical-scale-calibration.md)

## Design and results

The repair adds six first-motif slots per frame, bringing the total to 18 six-label slots with one unique separator each. Two probe slots remain independently shuffled in the early null and carry the reverse motif in the plant. Four training frames, one guard, and three held-out frames preserve the split and the six held-out probe trials. The scorer, conditional tail cutoff and charged cost comparisons carry forward from the original calibration. The three-group smoke panel used its own namespace. The reserved run used 200 fresh groups, with 600 conditions and 1,200 scores.

| Decision | Registered gate | Result |
|---|---:|---:|
| Possible false second support | At most 10/200 | 1/200, one-sided upper bound 3.3743% |
| Exact planted pair detection | At least 174/200 | 200/200, one-sided lower bound 97.6346% |
| Both growth comparisons pass | At least 180/200 | 199/200 |

All scores resolved. The two bounds use tail error 1/120 each. Unresolved or unstarted nulls count as possible false supports, and unresolved or unstarted plants count as misses. Unavailable comparisons fail in the fixed ordering denominator. [Summary and digests](evidence/E01-G1-small-scale-repair-v1-summary.json) · [Per-group ledger](evidence/E01-G1-small-scale-repair-v1-groups.csv)

The early single fit found all 48 first-motif placements in its three held-out frames. Its held-out length was 57 to 87 bits below Huffman in every group and also beat the total charged baseline. In the 199 groups with a supported early single entry, repetition held at 197 definition bits and diversification rose to 394 bits. The remaining group, `small-088`, supported the two-label nominee `[4, 1]` in the early null. It matched four of six probe slots with an exact conditional tail of about 0.00875. That early dictionary failed both ordering comparisons. Across the panel, coding gains alone favored two entries in 39 early nulls, and the conditional test screened out 38 of those.

The revised candidate uses 126, 168, and 336 sites. The 84-site result remains part of the development record. Critical invariants and the sealed blind roster still require separate checks. [G1 candidate profile](G1-candidate-profile.md)

## Reproduction

```sh
python3 -B scripts/calibrate_g1_scales.py --protocol protocols/E01-G1-small-scale-repair.json plan
python3 -B scripts/calibrate_g1_scales.py --protocol protocols/E01-G1-small-scale-repair.json run build/g1-small-scale-repair-v1 --evaluator build/release/clab-eval
python3 -B scripts/calibrate_g1_scales.py --protocol protocols/E01-G1-small-scale-repair.json audit build/g1-small-scale-repair-v1
```

The read-only audit reconstructed both the new report and the older three-scale report byte for byte. A separate calculation verified 600 trace digests, 239 conditional tails and both confidence bounds. Both Release tests passed.
