# Field quantization, spatial signal, and code cost

This E01e ablation reuses F14's matched-histogram triangle waves at frequencies 1 and 5 and their physical lag of 1/8. The continuum correlations are +0.6875 and −0.6875. Each wave is scaled to an amplitude of 1/4, 1/16, or 1/64. Its value range either starts at 1/4 or is centered at 1/4. This shifts the samples relative to the bin edges while keeping native spatial correlations and amplitude fixed. [Ablation protocol](../protocols/E01-F14-field-quantization-ablation.json) · [F14 parent check](E01-F14-field-precision.md)

The reserved panel crosses 64, 128, and 256 sites with the three amplitudes, both placements, and 2, 4, 6, 8, and 16 bits. Each of the 90 pairs contains both frequencies. The production quantizer uses uniform bins over `[0, 1]` and evaluates midpoint reconstructions. A constant projection has undefined correlation. Otherwise, a pair passes when the reconstructed correlations preserve the native ordering and both are within 0.05 of the continuum values. Ordered pairs outside that tolerance and absent or reversed orderings are recorded separately.

Each projected field also goes through the five-family categorical comparison. The reported minimum includes the family tag, header, model, and payload for exactly reconstructing the projected labels. Quantizer depth controls the number of bins. The categorical code still charges its specified model and symbol widths. The runner compares every result with its matched 16-bit reference, retaining unresolved and unstarted pairs in their denominators. [Categorical code accounting](E01-baseline-comparison.md)

## Readiness

```sh
cmake --preset release
cmake --build --preset release
c++ -std=c++20 -O2 -Iinclude scripts/project_field.cpp build/release/libobservation.a build/release/libfoundation.a -o build/release/clab-project-field
python3 scripts/ablate_field_quantization.py plan
python3 scripts/ablate_field_quantization.py smoke --projector build/release/clab-project-field --eval build/release/clab-eval --out build/field-quantization-smoke
python3 scripts/ablate_field_quantization.py audit build/field-quantization-smoke
```

On the separate 32-site smoke grid, all 30 pairs completed. Twelve met the correlation tolerance, three collapsed, and three had nonconstant projections that tied on correlation. The remaining twelve preserved the expected order outside the tolerance. An independent reference reproduced all 60 projections and 300 baseline costs. Both release tests passed. [Smoke evidence](evidence/E01-F14-field-quantization-ablation-v1-smoke.json)

The `ablation` command takes the same arguments as `smoke` and requires a fresh output directory.

## Registered results

All 90 pairs completed from registration commit `8fd194df855c617749e63437735c1247bd48b723` with the macOS arm64 release quantizer and evaluator. Each depth had 18 matched pairs. [Per-pair ledger](evidence/E01-F14-field-quantization-ablation-v1-pairs.jsonl)

| Quantizer bits | Within tolerance | Ordered outside tolerance | Tied correlations | Constant projections |
|---:|---:|---:|---:|---:|
| 2 | 0 | 9 | 3 | 6 |
| 4 | 6 | 6 | 3 | 3 |
| 6 | 12 | 3 | 3 | 0 |
| 8 | 18 | 0 | 0 | 0 |
| 16 | 18 | 0 | 0 | 0 |

Every failure of strict ordering with defined correlation was a tie. When a wave began at a bin edge and its amplitude equaled one bin width, only its peak entered the next bin. At a nonzero lag, both projected waves then had correlation −1/(n−1) on an n-site grid. Placing the same low-amplitude waves across the edge preserved the expected ordering at these depths, with errors beyond the tolerance.

Eight bits were sufficient on all three reserved grids. The largest error was 0.0278. On the separate 32-site smoke grid, both lowest-amplitude placements missed the tolerance at eight bits. The frequency-five error there was 0.0553.

At eight bits, 28 of 36 fields used fewer categorical code bits than their 16-bit references, and eight tied. On the 256-site grid at amplitude 1/64, the two 16-bit fields each cost 6,103 bits. At eight bits they cost 395 and 743 bits and still met the correlation tolerance. At four bits, starting the same waves at a bin edge yielded a constant projection that cost 53 bits per field and had undefined correlation. The code costs measure storage of the projected labels, and the correlation check measures fidelity of the spatial signal.

The read-only audit reproduced the report byte for byte. An independent reference reconstructed all 180 projections and correlations and verified all 900 candidate code lengths and family selections. The raw archive is at `build/field-quantization-ablation-v1`. The findings cover these analytic fields and their fixed lag and range. [Summary and digests](evidence/E01-F14-field-quantization-ablation-v1-summary.json)
