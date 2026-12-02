# Predictive-state occupancy for categorical contexts

`clab-eval --categorical-context-states TRAIN GUARD TEST SITE ALPHABET DEPTH HORIZON JS_MILLIBITS TRACE.cltr` adds a state-occupancy diagnostic to the existing forecast losses. The Jensen–Shannon threshold is an integer from 0 to 1000 thousandths of a bit. The C++ scorers accept the same threshold as an optional final argument. The mode reports `categorical.context_states.v1`. [Protocol](../protocols/E01-T09-context-states.json) · [Horizon contract](E01-T09-context-horizon.md)

Each supported nonempty suffix has a horizon-specific distribution with the same Jeffreys smoothing as the scorer. The clustering pass visits suffixes by first training target and then by increasing suffix length. It assigns each suffix to the first existing representative within the declared Jensen–Shannon divergence or makes it a representative. Representatives are frozen. A threshold of zero compares the smoothed probabilities exactly. The radius bounds distance to the representative.

At test time, the longest available supported suffix determines the assignment. An IID fallback counts as unknown. The report includes the number of supported contexts and trained states, each state's held-out count in representative order, and the unknown count and fraction. It computes Shannon entropy over the known assignments only and leaves entropy blank when every assignment is unknown. States with zero held-out assignments remain in the count vector. The prediction losses use the original context distributions.

## Verification

The alternating-sequence fixture had four supported suffixes. Exact matching yielded three states, a 0.001-bit threshold yielded two, and a 1-bit threshold yielded one. At 0.001 bits, each known state received one target and a third target was unknown. This gave 1 bit of entropy among known assignments and an unknown fraction of one third. Independent checks bracketed the divergence between the two representatives and verified the 32-occurrence support rule, label renaming, and four-step causal gaps. The diagnostics remained identical when only the last scored target changed, while its loss changed. [Fixture evidence](evidence/E01-T09-context-states-v1.json)

Both legacy context reports reproduced their published fixture digests. The state entropy is an unadjusted occupancy measure at a declared threshold. Threshold calibration, baseline adjustment, and population verification remain open. [G1 status](G1-status.md)
