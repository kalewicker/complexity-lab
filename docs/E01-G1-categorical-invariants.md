# G1 categorical candidate invariant checks

All 150 registered invariant comparisons passed at 126, 168, and 336 sites. The panel also passed all 18 reference checks, including detection of each planted pair and support for the first motif under repetition. It used two fresh development groups at each scale, each with an early null, repetition control, and reverse-motif plant. All cases used the candidate scorer, conditional support rule, and observation split. [Protocol](../protocols/E01-G1-categorical-invariants.json) · [Summary and digests](evidence/E01-G1-categorical-invariants-v1-summary.json) · [Per-case ledger](evidence/E01-G1-categorical-invariants-v1-checks.json)

| Invariant | Passed | Evidence |
|---|---:|---|
| F11 categorical relabeling | 54/54 | Three bijections per reference preserved every cost, placement, and support decision. Applying the inverse bijection recovered the exact fitted single and pair definitions. |
| F12 common view | 18/18 | The open rectangular native lattice traces used reversed entity and endpoint order. Projection recovered the same categorical metadata values and identical on-wire observation chunks. All scorer results and evidence agreed exactly. |
| F19 availability and failure | 36/36 | The two temporal modes rejected missing end markers and corrupt suffix checksums without emitting score rows. Short windows, too few sites, and variable sites returned explicit statuses with blank score fields. The candidate adapter rejected approximate inputs. |
| F23 transport and cache | 42/42 | In 36 framing comparisons, costs, definitions, and support agreed after translating wire sequences to logical observation indices. Six Tier-0 cache cases each preserved the uncached CSV on population and readback. |

The F12 projection uses a declared row-major site map in rectangles of 3 × 42, 3 × 56, and 3 × 112. During smoke testing, the Python and C++ writers serialized metadata keys in different orders. The corrected comparison checks the parsed metadata and still requires exact bytes for the chunk stream. The 84-case corrected smoke passed before registration.

The F19 precision check exercises the candidate adapter because the raw evaluator can report costs on a trace marked approximate. The cache comparison applies to Tier-0 histogram evaluation. The temporal motif scorer is exercised directly on each wire layout. The panel covers the declared categorical representation and cases. The sealed G1 ordering evaluation still needs a frozen scorer and fixture roster. [G1 candidate profile](G1-candidate-profile.md) · [G1 status](G1-status.md)

## Reproduction

```sh
cmake --build --preset release
python3 -B scripts/check_g1_invariants.py run build/g1-invariants-v1 --eval build/release/clab-eval --core build/release/clab-tests
python3 -B scripts/check_g1_invariants.py audit build/g1-invariants-v1
```

The read-only audit regenerated the registered input bytes, checked the archived scorer and projection receipts, and reproduced the ledger and report byte for byte. Both Release tests passed.
