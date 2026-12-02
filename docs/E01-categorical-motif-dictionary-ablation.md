# Cost of adding a second motif

This E01e ablation compares an anchored one-entry dictionary with the same dictionary allowed to add a second entry during training. It reuses the parent populations and split of four training frames, one guard frame, and three test frames, each with 36 sites. In both populations, the first motif occupies the same prespecified six sites throughout the trace. [Ablation protocol](../protocols/E01-categorical-motif-dictionary-ablation.json) · [Parent calibration](E01-categorical-motif-dictionary-anchored-calibration.md)

Each plant places a second six-symbol block away from the anchor. The four matched versions retain its trained order in the first zero, one, two, or three test frames and reverse its order in the remaining frames. Training, guard, anchor, block positions, and each test frame's histogram are identical across versions. The exchangeable controls use the unmodified parent generator and are scored once. The reserved panel has 48 worlds per stratum and 240 scorer invocations.

The main statistic subtracts model and test bits at cap two from the same costs at cap one. Both caps charge their model once and score the same symbols. If training admits no second definition, cap two falls back to the anchored first entry for the ablation, with zero incremental gain. The report tracks this outcome separately. The evaluator also runs the parent's 99 anchor-preserving permutations using the same seed across each plant's four versions. Rank counts at 1/20 are descriptive. Runtime measures the full scorer subprocess, including permutation refits and trace reads.

## Readiness

```sh
python3 scripts/ablate_motif_dictionary.py plan
python3 scripts/ablate_motif_dictionary.py smoke --eval build/release/clab-eval --out build/dictionary-ablation-smoke
python3 scripts/ablate_motif_dictionary.py audit build/dictionary-ablation-smoke
```

All ten smoke invocations completed. Each smoke plant lost 200 bits with the trained order retained in zero test frames and lost 19 bits with one retained frame. It saved 162 bits with two retained frames and 343 bits with three. An independent replay matched all ten fits and 990 permutation gains. The audit rejected a receipt from another retention level and kept a missing cell and its pair in the fixed denominators. Both release tests passed. The parent archive still reproduced its original report byte for byte. [Smoke evidence](evidence/E01-categorical-motif-dictionary-ablation-v1-smoke.json)

The `ablation` command takes the same evaluator and output arguments and requires a fresh archive directory. The reserved seeds use a separate namespace.
