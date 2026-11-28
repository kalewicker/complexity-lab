# F23 deterministic transport invariance

The fixture writes the same 15 observations and their simulated-time and work stamps in three CLTR layouts. The observations include categorical frames, event counts, relational snapshots, and work ledgers. Multiple observations share a work count, so the comparison translates wire sequence numbers to observation ordinals using the declared record positions. It checks all other report fields exactly. [Protocol](../protocols/E01-F23-transport-invariance.json)

| Layout | Chunks, including end marker | Reports compared with plain layout |
|---|---:|---:|
| Plain | 16 | Reference |
| Four interleaved optional chunks | 20 | 16 / 16 exact |
| The same optional payloads split across eight chunks | 24 | 16 / 16 exact |

The inspector validated each chunk index. Trace hashes and wire sequence fields differed. All 32 semantic comparisons passed across Tier-0 metrics, categorical coding and motif modes, held-out scoring, and the temporal and permutation modes. Scores, statuses, boundaries after translation, and every permutation draw agreed exactly. [Report and trace digests](evidence/E01-F23-transport-invariance-v1.json)

Six independent Tier-0 evaluator processes ran in two batches of three against a shared histogram cache. Each report matched its uncached CSV byte for byte, as did a subsequent cached read. With the fragmented layout fixed, reversing a held-out motif reduced the anchored statistic from 367 to 178 bits.

The result covers optional transport framing and concurrent independent CLI evaluations. CLTR snapshot boundaries define the observations, so both their contents and their boundaries are fixed in this test. The evaluator currently runs each report serially. Internal thread-count invariance remains relevant if parallel evaluation is introduced. [G1 status](G1-status.md)
