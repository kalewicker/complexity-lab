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
