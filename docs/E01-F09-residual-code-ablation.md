# F09 with histogram-coded composition residuals

The earlier F09 learner found positive held-out savings in 57 of 60 shuffled controls against its fixed-width leaf code. This ablation reuses all 360 development inputs and the same three-rule search cap. It compares the original code with a residual code that pays one bit to choose fixed-width or histogram-conditioned enumerative coding. Each arm refits on the original training fold and scores the same held-out sequence. [Registered protocol](../protocols/E01-F09-residual-code-ablation.json) · [Parent development results](E01-F09-learned-composition.md)

The selectable code charges the selector in both the leaf baseline and the composed message. Both residual families write the gamma-coded token count plus one. The fixed-width family writes the token references directly. The enumerative family writes the gamma-coded occupied count plus one, then each occupied reference in ascending order and its gamma-coded count. If there are `M` distinct sequences with that histogram, the zero-based lexicographic rank uses `ceil(log2(M))` bits. The code chooses the shorter complete residual, preferring fixed width on ties. Each fitted rule still pays its arity, backward references, and change in dictionary header cost.

The histogram is transmitted for the residual being encoded. Rule discovery and ordering use training only. Held-out evaluation freezes those rules, and the residual encoder charges the observed histogram exactly. Both fitted messages reconstruct their original leaf sequences. The report compares modeled depth, charged gain and complete code lengths on each matched input.

## Readiness

```sh
python3 scripts/compare_composition_codes.py plan
python3 scripts/compare_composition_codes.py smoke
python3 scripts/motif_composition.py build/f09-learned-composition-smoke/group-000/16/plant_4/input.json --discover 3 --select-residual
```

The smoke replay verified 36 paired inputs and independently rebuilt 144 bitstreams. All six depth-four plants preserved depth four under the selectable code. All six shuffled controls had depth one under that code. Exhaustive small ranks and malformed histogram, rank, and bitstream checks passed. Both Release tests passed. The earlier authored, learned and calibrated fixed-width reports reproduced byte for byte. [Smoke evidence](evidence/E01-F09-residual-code-ablation-v1-smoke.json)

Run `python3 scripts/compare_composition_codes.py ablation` for the registered development comparison. The replay verifies each input and fixed-width result against the published parent ledger. This is a descriptive code change on reused development worlds. The permutation calibration applies to the original fixed-width statistic. [Fixed-width calibration](E01-F09-composition-calibration.md)

## Paired development results

All 360 pairs completed from registration commit `8325293969ee4fcccf03bbd74f288a7dbf087112`. The selectable code preserved every planted supported depth from one through four. All 60 training-only controls still fitted depth four and had supported depth one. All 60 shuffled controls stopped at depth one during training under the selectable code. [Per-case ledger](evidence/E01-F09-residual-code-ablation-v1-cells.jsonl)

| Tiles per split | Shuffled positive gain, fixed width | Shuffled positive gain, selectable | Depth-four charged gain, selectable |
|---:|---:|---:|---:|
| 16 | 17 / 20 | 0 / 20 | 142 bits |
| 32 | 20 / 20 | 0 / 20 | 314 bits |
| 64 | 20 / 20 | 0 / 20 | 679 bits |

At 16 tiles, the depth-four plant's leaf-only code decreased from 574 to 434 bits. Its fitted composition cost changed from 291 to 292 bits, accounting for the selector. The stronger leaf code therefore removed 141 bits from the reported gain while preserving supported depth four. At 64 tiles the same comparison reduced the leaf-only code from 2,258 to 1,647 bits.

The read-only replay reproduced the report byte for byte. An independent implementation compared the two residual costs, exhaustively checked the training choices, and rebuilt all 1,440 bitstreams for the 720 fitted cases. The change addresses the observed baseline artifact on these reused worlds. A subsequent fresh calibration passed its shuffle-null and sensitivity criteria at 16 tiles per split. [Summary and digests](evidence/E01-F09-residual-code-ablation-v1-summary.json) · [Fresh calibration](E01-F09-selectable-calibration.md)
