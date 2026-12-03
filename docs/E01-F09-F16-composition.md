# Supported depth in authored motif compositions

This T10 reference takes frozen categorical motifs with the same exact identities and definition costs used by motif history. Each supplied candidate concatenates earlier definitions in order. Every candidate after the first depends on its predecessor. The F09 development fixture supplies chains with one through four levels. The F16 control supplies a singleton wrapper at each new level. [Registered protocol](../protocols/E01-F09-F16-composition.json) · [Motif history](E01-F10-F18-motif-history.md)

Both codes in each comparison use the same frozen leaves and reference width. The stream starts with the gamma-coded number of fitted rules plus one. Each rule contains a gamma-coded arity and fixed-width backward references to its children. The remaining stream contains a gamma-coded token count plus one and its fixed-width references. Each comparison pays the full incremental dictionary cost, including any change to the rule-count header. The fitted training and held-out bitstreams decode to their original frozen-motif token sequences.

The trainer scans left to right for disjoint occurrences and fits a rule only when it strictly lowers full training cost. Singleton wrappers and duplicate flattened definitions receive explicit statuses. The held-out evaluator applies the frozen training rules in the same order. A level contributes to supported depth only when its predecessor is supported and its held-out gain stays positive after the rule cost. The marginal gains telescope to the difference between the leaf-only held-out code and the supported prefix code.

Each fixture uses 16, 32, or 64 tile copies per split. After each tile it independently draws one of two separator motifs. The training-only control uses the same training tape and the same held-out histogram as the depth-four plant. Reversing the leaves within each held-out tile removes the trained matches while keeping every leaf count. The registered checks cover depths, occurrence counts, marginal costs, complete code lengths, and both round trips.

## Readiness

```sh
python3 scripts/check_motif_composition.py plan
python3 scripts/check_motif_composition.py smoke --out build/f09-f16-composition-smoke
python3 scripts/motif_composition.py build/f09-f16-composition-smoke/group-000/16/plant_4/input.json
python3 scripts/check_motif_composition.py audit build/f09-f16-composition-smoke
```

All 36 smoke cells passed. An independent bitstream builder reproduced both codes for every case through the normal CLI. Readiness checks covered a changed leaf identity, a forward reference, a duplicate expansion, truncated and trailing bits, a substituted fixture, and a missing archive cell. The original F10/F18 history report remained byte-identical after sharing the frozen identity calculation. Both Release tests passed. [Smoke evidence](evidence/E01-F09-F16-composition-v1-smoke.json)

Use `development` in place of `smoke` with a fresh output directory for the 20-group roster. This milestone evaluates supplied nominations over a frozen motif alphabet. Discovery, general composition DAGs, and independent support calibration remain separate work.

## Development results

All 360 cases from registration commit `3ef8b2843fc25ee2200802edf706fa8763c96619` passed. At each scale, all 20 groups recovered supported depths one through four on the corresponding planted chains. The table gives the full charged held-out savings over the leaf-only stream for each case. [Per-case ledger](evidence/E01-F09-F16-composition-v1-cells.jsonl)

| Tile copies per split | Depth two | Depth three | Depth four |
|---:|---:|---:|---:|
| 16 | 51 bits | 106 bits | 157 bits |
| 32 | 115 bits | 234 bits | 349 bits |
| 64 | 243 bits | 490 bits | 733 bits |

The singleton controls had raw depth four and supported depth one. The training-only control fitted the same three rules as the depth-four plant. It had zero matches in held-out tiles, paid 37 extra bits to encode the fitted dictionary, and retained supported depth one. In the depth-four plant at 16 copies, the same dictionary reduced held-out cost from 334 to 177 bits.

The read-only replay reproduced the report byte for byte. An independent implementation rebuilt all 720 fitted bitstreams and checked all 360 results through the normal CLI. The raw archive is at `build/f09-f16-composition-development-v1`. [Summary and digests](evidence/E01-F09-F16-composition-v1-summary.json)

A follow-up learned adjacent pairs from training. It recovered the planted depths, and 57 of 60 histogram-matched shuffled controls also improved on the fixed-width leaf code. [Learned composition results](E01-F09-learned-composition.md)
