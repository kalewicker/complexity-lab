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

## Registered results

The panel ran once from registration commit `aa47ca6f830d1eb8bea215b6f2b11f54cd037929` using the macOS arm64 release evaluator. All 240 invocations completed, with 48 worlds in each row. [Per-cell ledger](evidence/E01-categorical-motif-dictionary-ablation-v1-cells.jsonl)

| Held-out condition | Positive charged gain | No pair admitted | Charged gain in bits, min / median / max | Rank ≤ 1/20 |
|---|---:|---:|---:|---:|
| Exchangeable control | 26 | 22 | 0 / 83 / 153 | 0 |
| Plant, order retained in zero frames | 0 | 0 | −200 / −200 / −200 | 0 |
| Plant, order retained in one frame | 0 | 0 | −19 / −19 / −11 | 0 |
| Plant, order retained in two frames | 48 | 0 | 162 / 162 / 178 | 48 |
| Plant, order retained in three frames | 48 | 0 | 343 / 343 / 367 | 48 |

The second plant definition cost 197 bits. Each observed match replaced six 32-bit literals and added a count and position cost to its placement stream. Across the registered positions, one match recovered 181–189 bits relative to a frame with the second entry unused. Two matches were the minimum needed to save bits in every plant. With no matches, the second entry paid its 197-bit definition and one empty placement bit in each of the three test frames.

Chance adjacency gave 26 exchangeable controls positive charged gain of 83–153 bits. None reached the permutation cutoff. Positive gain alone would therefore have flagged more than half of these controls. The 22 worlds without an admitted pair remained in the denominator with zero incremental gain.

Median elapsed subprocess times across the five conditions were 57.9–58.1 ms, including all 99 permutation refits per invocation. The read-only audit reproduced the report byte for byte. An independent implementation regenerated the registered traces, verified the matched test edits, reconstructed the observed coding costs, and reproduced all 23,760 permutation gains and ranks. The raw archive is at `build/dictionary-ablation-v1`. Results cover this anchored six-symbol plant and observation budget. [Summary and digests](evidence/E01-categorical-motif-dictionary-ablation-v1-summary.json)
