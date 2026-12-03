# Learning motif compositions from training

This F09 follow-up learns an ordered binary composition chain over frozen categorical motifs. The learner enumerates adjacent pairs in the current training stream. After the first merge, a candidate must contain the previous fitted rule. It rejects duplicate flattened definitions, pays the full incremental dictionary cost, and chooses the positive training gain with the largest savings. Ties favor the first training occurrence. It stops after three rules or when no candidate lowers the training code. The held-out score uses the frozen chain and existing composition code. [Registered protocol](../protocols/E01-F09-learned-composition.json) · [Authored composition reference](E01-F09-F16-composition.md)

The panel uses 16, 32, and 64 tiles per split. Each tile ends with a separator used only once in that fold, so repeated adjacency in the planted streams comes from the tile interior. All scales share the same 68 frozen leaf definitions and seven-bit references. Plant widths range from one to four leaves. The training-only control keeps the depth-four training tape and reverses the leaves within each held-out tile. The shuffled control independently permutes the two depth-four streams while preserving each fold's histogram.

The fixed checks require the declared fitted and supported depths for all planted and training-only cases. The shuffled control reports exact counts and gains descriptively. A positive held-out saving is relative to the fixed-width leaf code and carries that baseline's limitations.

## Readiness

```sh
python3 scripts/check_learned_composition.py plan
python3 scripts/check_learned_composition.py smoke --out build/f09-learned-composition-smoke
python3 scripts/motif_composition.py build/f09-learned-composition-smoke/group-000/16/plant_4/input.json --discover 3
python3 scripts/check_learned_composition.py audit build/f09-learned-composition-smoke
```

All 36 smoke cases completed and met their registered checks. The independent calculation exhaustively checked nominations, verified that matching training tapes produced identical fits, and rebuilt all 72 bitstreams. The CLI rejected prefilled nominations and invalid rule budgets in discovery mode. A substituted input and a missing case kept their explicit archive statuses. The previous authored-composition report reproduced byte for byte. Both Release tests passed. [Smoke evidence](evidence/E01-F09-learned-composition-v1-smoke.json)

Run `development` with a fresh directory for the 20-group roster. The outcome applies to this bounded chain learner over frozen leaves and the declared baseline.
