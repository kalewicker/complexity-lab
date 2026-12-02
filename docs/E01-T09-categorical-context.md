# One-step categorical context prediction

`clab::score_categorical_context` takes separate training and test sequences and returns held-out predictive loss in bits. Labels are ordinal codes in a declared alphabet of at most 64 categories. Each sequence is capped at 4,096 symbols. The first eight test symbols supply causal history and are excluded from every predictor's scored targets. The caller defines the observable and sample stride. [Protocol](../protocols/E01-T09-categorical-context.json)

The context model fits suffixes up to the requested depth, with a maximum of eight. For each target, it uses the longest suffix with at least 32 training occurrences, backing off to the training IID histogram as needed. Both models use a Jeffreys half-count per category. The report counts how many test targets used each depth. Training-unseen labels can have positive probability if they belong to the declared alphabet.

The lag-one comparator estimates match probability at lag one. The periodic comparator chooses a lag from two through eight by minimum training loss, breaking ties in favor of the smaller lag when the computed losses agree. Both use a half-count for each binary match outcome and divide the mismatch probability uniformly among the other labels. The result reports the signed gain per target from comparing context loss with the minimum held-out loss among IID, lag one, and the fitted periodic predictor. These are predictive losses with trained models supplied. Model-description costs are a separate quantity.

## Development results

All three fixtures scored the same 504 targets per predictor. An independent implementation reproduced the fitted lags and all losses. The implementation checks also cover exact half-count witnesses, frozen test predictions, the 32-occurrence backoff boundary, label remapping, and absent costs for short, unsupported, or over-budget observations. The depth-zero ablation reproduced IID loss on the same targets. [Per-fixture results](evidence/E01-T09-categorical-context-v1.csv)

| Fixture | Fitted periodic lag | Context gain (bits per symbol) | Development criterion |
|---|---:|---:|---|
| IID fair bits | 2 | −0.00353 | Pass, at most +0.05 |
| Period-seven word | 7 | −0.85714 | Pass, lag seven and gain at most zero |
| Noisy second-order XOR | 3 | +0.19831 | Missed the +0.20 threshold |

The XOR rule gives the lag-three baseline predictive power. Substituting the previous step's update shows that the current bit equals the bit three steps back, flipped if exactly one of the last two noise draws flipped. The context model lowered loss from 306.02 to 206.07 bits against that lag-three comparator. The development threshold remains recorded as a miss.

The installed evaluator library accepts caller-supplied sequences, and the CLTR adapter exposes the same scorer for a declared site across trace windows. Explicit one- and four-step forecasts and a predictive-state occupancy diagnostic are available. Population calibration and baseline adjustment remain open. [Trace adapter](E01-T09-context-trace.md) · [Direct horizon forecasts](E01-T09-context-horizon.md) · [Predictive-state occupancy](E01-T09-context-states.md) · [G1 status](G1-status.md)
