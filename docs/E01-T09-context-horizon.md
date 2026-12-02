# Direct categorical forecasts at one and four steps

`clab-eval --categorical-context-horizon TRAIN GUARD TEST SITE ALPHABET DEPTH HORIZON TRACE.cltr` accepts horizon 1 or 4. The C++ context scorers accept the same horizon as a final argument. The original one-step command retains its CSV format. The horizon command records the chosen horizon under code ID `categorical.context_horizon.v1`. [Protocol](../protocols/E01-T09-context-horizon.json)

For target index `i` and horizon `h`, the last observed label is at index `i - h`. The context table is fit directly on training suffixes paired with labels `h` steps later. The predictor uses the longest suffix with at least 32 training occurrences, backing off to shorter suffixes and then the training IID histogram. Training, guard, and test boundaries follow the existing trace adapter. [Trace window contract](E01-T09-context-trace.md)

The persistence baseline uses the last observed label as its reference. The periodic baseline selects its period on training using the one-step procedure, steps back whole periods to the most recent observed label at the target phase, and refits the match probability at that lag using training only. For example, a period of three uses a lag of six for a four-step target. All predictors score the same targets within a report. The first target is at zero-based test index 8 for horizon 1 and 11 for horizon 4. Gains across horizons therefore use different target sets by default.

## Verification

The four-step fixture scores two targets with 40 zero training labels. All four predictor losses agree with hand calculations. Changing the two labels inside both unobserved gaps leaves the report byte-identical. Changing the last observed label for the second forecast changes its context loss and triggers depth-zero backoff. The period-three fixture confirms the lag-six baseline and the associated held-out loss. The checks also cover the depth-zero IID comparison, insufficient test length, invalid horizons, and a damaged trace suffix. [Fixture evidence](evidence/E01-T09-context-horizon-v1.json)

The original one-step fixture reproduced its published trace and CSV digests. An additional diagnostic groups horizon-specific forecast distributions and reports held-out assignment coverage. Population calibration remains open. [Predictive-state occupancy](E01-T09-context-states.md) · [G1 status](G1-status.md)
