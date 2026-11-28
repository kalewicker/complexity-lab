# F19 trace failures and unavailable scores

The F19 panel checks whether the evaluator distinguishes a failed trace from a complete trace with insufficient observations, an unsupported channel, or a code budget limit. It also checks that meaningful zero values still appear for valid observations. [Protocol](../protocols/E01-F19-trace-availability.json)

## Trace failures

The fixture includes a complete temporal scoring window and then varies the file ending. All **112 comparisons** across seven failure cases and 16 evaluator modes returned exit 1 with a diagnostic. The seven temporal modes emitted no CSV. The nine streaming modes emitted their checked prefix rows when the error came after those observations. Consumers must discard streaming CSV when the evaluator exits nonzero.

| Input error | Evaluator exit | Inspector with prefix recovery |
|---|---:|---|
| Missing path | 1 | Exit 1 |
| Short metadata | 1 | Exit 1 |
| Missing end marker | 1 | Exit 3, 11 checked records |
| Torn snapshot payload after the scoring window | 1 | Exit 3, 11 checked records |
| Bad suffix checksum | 1 | Exit 1 |
| Unknown required suffix chunk | 1 | Exit 1 |
| Trailing bytes after the end marker | 1 | Exit 1 |

## Unavailable and zero-valued scores

Across all 28 complete-trace checks, the temporal modes reported explicit statuses and reasons, with blank cost, score, and rank fields. The permutation modes completed zero draws for unavailable observations.

| Complete trace or requested window | Status | Reason |
|---|---|---|
| No categorical snapshots | `unsupported` | `no_categorical_snapshots` |
| Variable sites | `unsupported` | `fixed_sites_required` |
| Too few snapshots | `insufficient_data` | `too_few_snapshots` |
| Window exceeds the code budget | `budget_exceeded` | `code_limit` |

An empty categorical snapshot counted zero symbols and had blank entropy with `insufficient_data`. A uniform nonempty snapshot had valid entropy zero. A completed permutation fixture with no admitted training motif reported a valid statistic of zero and rank 20/20, with all 19 draws completed. The [machine-readable results](evidence/E01-F19-trace-availability-v1.json) describe the covered CLI modes and cases. F19 coverage applies to those strict CLI paths and the inspector’s explicit recovery mode. [G1 status](G1-status.md)
