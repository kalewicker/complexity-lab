# Baseline-adjusted predictive-state entropy

`clab-eval --categorical-context-adjustment TRAIN GUARD TEST SITE ALPHABET DEPTH HORIZON JS_MILLIBITS TRACE.cltr` adds a matched simple-baseline entropy and an excess entropy diagnostic to the state report. The C++ state result exposes the same fields. The existing state report uses its original schema. [Protocol](../protocols/E01-T09-context-baseline-adjustment.json) · [State report](E01-T09-context-states.md)

The comparator is the IID, persistence, or periodic forecast with the lowest total held-out loss over all scored targets. Ties prefer IID, then persistence, then periodic. Both entropy estimates use exactly those targets with known context assignments. IID has one predictive distribution. Persistence and periodic forecasts depend on their causal reference label. Forecasts with different reference labels swap two probabilities, so all pairs have the same Jensen–Shannon divergence. They form one state when that divergence is at most the declared threshold. Otherwise, each occupied reference label has its own state.

The report computes `excess_entropy_bits = max(0, known_state_entropy_bits - simple_entropy_bits)`. Both entropy fields used in the subtraction are absent when there are no known context assignments. The forecast gain still compares prediction loss over all scored targets. Excess entropy is a diagnostic at the declared radius. The planned dynamical complexity score also requires a calibrated positive predictive gain.

## Verification

Alternating labels yielded 1 bit of entropy for both the context predictor and the winning persistence baseline, leaving zero excess. The period-four word `0001` yielded 1 bit for the context predictor and 0.81128 bits for the periodic baseline, giving 0.18872 bits of excess. The context predictor's gain on that fixture was −0.50139 bits per symbol. The baseline's forecast remained stronger even with positive excess entropy.

An independent check reconstructed the baseline reference labels on the known-target subset when a label was unseen in training. Additional checks covered relabeling, a threshold that merges all states, a singleton alphabet, all-unknown assignments, and insufficient input. The original state report reproduced its published digest. [Fixture evidence](evidence/E01-T09-context-baseline-adjustment-v1.json)

The registered joint gate passed all four population criteria. It screened out all 200 periodic control worlds, each of which had positive excess entropy and inferior forecasts. [Calibration results](E01-T09-context-gain-calibration.md)
