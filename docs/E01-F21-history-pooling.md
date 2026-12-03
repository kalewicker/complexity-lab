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

## Development results

The registered analysis at commit `0eb01274f6a522cd086e2c694610d566642665c5` verified all 80 archived pairs. Each row below represents 20 plants or 20 IID controls. Median gains are in bits per original fine-label target. [Per-pair ledger](evidence/E01-F21-history-pooling-v1-pairs.jsonl)

| Population | Alphabet | Raw median gain | Alias-bit median gain | Signal-bit median gain | Signal-bit worlds at or above 0.05 |
|---|---:|---:|---:|---:|---:|
| IID | 16 | −0.0409 | −0.0099 | −0.0124 | 0 / 20 |
| IID | 32 | −0.1707 | −0.0217 | −0.0218 | 0 / 20 |
| Second order | 16 | −0.0504 | −0.0204 | +0.2314 | 20 / 20 |
| Second order | 32 | −0.1684 | −0.0271 | +0.2240 | 20 / 20 |

Every raw and alias-bit comparison stayed below the gain cutoff. Both pooling maps supplied a supported two-label history for all 10,080 targets in each population and alphabet. Among plants, the signal map improved the median paired gain by 0.2871 bits per target at 16 labels and 0.3992 at 32. The alias map improved the median paired gain by 0.0321 and 0.1368 bits respectively. Pooling incidental labels reduced the prediction penalty in these worlds, while preserving the informative bit in the history keys recovered the second-order signal.

The read-only replay matched byte for byte. An independent calculation checked all 240 fine-label forecast scores against the original trace and scorer receipts. These results concern the known mapping and the held-out forecast component on reused development worlds. Learning a mapping and validating the full gate on fresh data remain open. [Summary and digests](evidence/E01-F21-history-pooling-v1-summary.json)
