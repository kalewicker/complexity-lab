# Categorical context prediction from a CLTR trace

`clab-eval --categorical-context TRAIN GUARD TEST SITE ALPHABET DEPTH TRACE.cltr` scores one zero-based site across fixed-site categorical snapshots. The three window lengths must be positive. `ALPHABET` declares the number of labels, from 1 to 64, and `DEPTH` limits context length from 0 to 8. The C++ equivalent is `clab::score_categorical_context_temporal`. [Protocol](../protocols/E01-T09-context-trace.json)

The reader counts only categorical snapshots toward the split and requires strictly increasing simulated time within the selected window. Guard labels are skipped. The first eight test labels supply causal history, and every predictor scores the remaining targets. Lags count snapshots and can span uneven intervals in simulated time. The CSV records the train-end, test-start, and test-end stamps, with the test-start stamp marking the start of warm-up.

The report includes IID, lag-one, fitted periodic, and context loss in bits, plus the signed context gain per scored symbol. The space-separated depth counts run from zero through eight. Only the selected training and test labels must belong to the declared alphabet. Each of these windows is capped at 4,096 snapshots.

## Verification

The independent fixture uses 40 zero training labels and ten test labels at site 1. Eight test zeros warm up the predictor. It then scores a one using depth one and a zero using depth zero because the preceding one was absent in training. Its frozen IID and context losses were independently derived as `log2(83) + log2(83/81)` and `log2(81) + log2(83/81)` bits. The lag comparators also matched their hand-computed losses. Depth zero exactly reproduced IID loss on the same targets. [Fixture evidence](evidence/E01-T09-context-trace-v1.json)

The guard, other site, and tail labels were changed together and produced identical reports. Optional transport chunks changed wire sequence numbers while leaving the other fields unchanged. The reader validates the full trace before writing CSV. A damaged suffix fails with exit 1. Complete traces with missing observations, unsuitable timestamps or alphabet, or a code limit return explicit statuses with blank costs. Invalid CLI parameters exit 2.

The adapter uses the existing one-step predictor and extends its coverage to the trace and CLI paths. The explicit-horizon command also supports four-step targets, and the state diagnostic reports clustering and held-out coverage. The development experiment's noisy XOR result remains below its registered threshold. Population calibration remains open. [Direct horizon forecasts](E01-T09-context-horizon.md) · [Predictive-state occupancy](E01-T09-context-states.md) · [Predictor development results](E01-T09-categorical-context.md)
