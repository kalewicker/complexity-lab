# F21 history pooling diagnosis

F21 lost the second-order signal at 16 and 32 labels despite full assignment coverage. This diagnosis compares three ways of indexing history on those same recorded worlds. Each predicts exactly the original 16- or 32-label targets using the same training split, support minimum of 32, and half-count smoothing. [Diagnosis protocol](../protocols/E01-F21-history-pooling.json) · [Original F21 results](E01-F21-context-cardinality.md)

| History key | Definition |
|---|---|
| Raw label | Use each fine label directly |
| Signal bit | Group labels by parity, using the known bit preserved by the generator |
| Alias bit | Group labels by the next bit of the label, using an incidental alias with the same number of groups |

The only change is the history key. Each supported key estimates a distribution over the full target alphabet. All three views use the longest supported suffix and the same fine-label IID fallback. Each cell scores the original 504 test targets. The guard contributes to neither fitting nor scoring.

For each view, gain is the archived raw gain plus the paired reduction in held-out context loss per target. This holds the original best simple baseline fixed. The reported counts use the parent's 0.05-bit predictive-gain cutoff. The diagnosis evaluates the forecast component of the gate using the known generator mapping.

The protocol pins the published development ledger and the original smoke report. The analysis regenerates the exact traces and checks their digests and raw support counts. A clean checkout can reproduce the development report from committed inputs. The optional smoke replay uses the local smoke archive.

```sh
python3 scripts/diagnose_context_pooling.py plan
python3 scripts/diagnose_context_pooling.py smoke build/f21-context-cardinality-smoke
python3 scripts/diagnose_context_pooling.py development
```

The smoke replay verified all eight archived cells and reproduced its output byte for byte. At both alphabet sizes, signal-bit histories crossed the gain cutoff in both plants. The raw and alias-bit histories stayed below the cutoff, as did all IID comparisons. A separate implementation checked the three views against the original fine-label traces and scorer receipts. [Smoke evidence](evidence/E01-F21-history-pooling-v1-smoke.json)
