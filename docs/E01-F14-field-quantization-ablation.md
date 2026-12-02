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
