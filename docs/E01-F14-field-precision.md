# F14 field precision and grid refinement

`clab::FieldQuantizer` projects a finite binary64 field into categorical labels using uniform bins on a declared range. The range must have positive finite width. The quantizer accepts 1 to 32 bits, places the upper endpoint in the last bin, and reconstructs each label at its bin midpoint. It reports low and high clipping separately. NaNs or infinities withhold the entire categorical snapshot and leave separate counts. The caller retains the physical range, bit depth, geometry, and loss counts alongside any trace. [Protocol](../protocols/E01-F14-field-precision.json)

## Verification

The fixture evaluates one-period and five-period triangle waves on the periodic unit interval at 64, 128, and 256 sites. The phases permute the same samples on each grid, so the fields have identical histograms. A lag of 1/8 in physical units corresponds to 8, 16, and 32 sites. The exact continuum correlations at that lag are +0.6875 and −0.6875.

All nine precision and grid combinations preserved the expected lag-correlation ordering. Native errors relative to the continuum were at most 0.000366. Reconstructed errors were at most 0.00300, within the registered 0.05 tolerance. All 18 projections met the half-bin reconstruction bound, and the CLTR evaluator reported identical entropy within every matched pair. The correlation itself is computed in the fixture on native and midpoint-reconstructed values. An independent rational calculation reproduced the correlations, error measurements, bin counts, and entropy. [Full report](evidence/E01-F14-field-precision-v1.csv)

| Bits at 256 sites | Distinct bins from 129 sampled levels | Maximum reconstruction error | Shared entropy (bits per symbol) |
|---:|---:|---:|---:|
| 4 | 16 | 0.03125 | 3.99965 |
| 8 | 129 | 0.001953125 | 7.00781 |
| 16 | 129 | 0.00000762939 | 7.00781 |

The 4-bit encoding merges many values at fine resolution. The 8- and 16-bit encodings preserve the same sample distinctions here, even though 16-bit midpoint reconstruction is closer to the field. This fixture establishes robustness for one spatial diagnostic and two analytic fields. Native field dynamics, codecs, and structural-score invariance remain open. [G1 status](G1-status.md)
