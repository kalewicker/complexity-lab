# G1 blind ordering registration and handoff

The candidate source, scorer binary, fixture recipe, and decision rules are frozen for a public rehearsal and ready for an independent operator to instantiate the sealed roster. G1 admission remains open pending that run. [Protocol](../protocols/E01-G1-blind-ordering.json) · [Frozen local submission](evidence/E01-G1-blind-ordering-v1-freeze.json) · [Candidate profile](G1-candidate-profile.md)

The roster fixes 50 matched groups at each of 126, 168, and 336 sites. Each group contains early, repetition, and diversification traces, evaluated by the two pinned scorer modes. This reserves 450 conditions, 900 scores and 300 ordering comparisons. Each scale requires at least 90 of its 100 comparisons. Both comparisons require support for exactly the known first motif at the early endpoint. Diversification must add definition bits. The absolute repetition change must stay within 10% of that positive gain. Each unavailable comparison fails in the fixed denominator.

## Independent operator handoff

The verified operator kit contains the frozen macOS arm64 evaluator, its freeze receipt, a Git bundle of public source, checksums, and step-by-step instructions. It runs on macOS 15 or later with Python 3.10 or later and Git. The clean checkout reproduced the published public rehearsal and audit byte for byte without downloading dependencies. The artifact manifest records the exact archive and component digests. [Operator kit verification](evidence/E01-G1-blind-ordering-v1-operator-kit.json)

1. Receive the frozen source and exact submitted evaluator build. The linked freeze receipt is for the macOS arm64 Release binary and binds that binary to the passing invariance evidence. For a build on another platform, use the frozen source, repeat the registered invariance panel with that build, and create its freeze receipt before creating the private namespace.
2. On a machine or in a directory controlled by the independent operator, create a private file containing 32 random bytes. Keep it and the concrete fixtures private through scoring. A recorded public seed hash and roster commitment are sufficient for the pre-run record.
3. Run `seal` and record the resulting `seal.json` before observing any scores. The commitment binds the frozen submission, namespace digest, all 150 slot IDs and all 450 expected trace digests. Keep that sealed bundle as the one attempt location. The operator's record establishes the provenance and ordering of the freeze, seal and run.
4. Run the evaluation, retain the ledger and receipts, and reconstruct it with `audit`. After closing the attempt, release the namespace or transfer it to an independent auditor together with the bundle and the pre-run commitment. The report must retain individual ordering failures and missing conditions.

The commands below assume the evaluator is available at `build/release/clab-eval` and the independent operator has already created `/private/operator/g1-namespace.bin`. Use the published freeze receipt for the matching binary. On a different host, run the [invariant panel](E01-G1-categorical-invariants.md) with that host's submitted binary, then run `python3 -B scripts/check_g1_blind.py freeze build/operator-freeze.json --eval build/release/clab-eval --invariants build/g1-invariants-v1/report.json` and pass that receipt to `seal`.

```sh
python3 -B scripts/check_g1_blind.py seal build/g1-sealed-v1 \
  --freeze docs/evidence/E01-G1-blind-ordering-v1-freeze.json \
  --namespace-file /private/operator/g1-namespace.bin
# Record seal.json before running scores.
python3 -B scripts/check_g1_blind.py run build/g1-sealed-v1 \
  --eval build/release/clab-eval --namespace-file /private/operator/g1-namespace.bin
python3 -B scripts/check_g1_blind.py audit build/g1-sealed-v1 \
  --namespace-file /private/operator/g1-namespace.bin
```

The runner refuses a different binary or a second launch in the attempt directory. If workers have stopped during an interrupted attempt, use `audit --recovery-ledger NEW_FILE` with the same bundle and namespace. This reconstructs the full roster from the available receipts and records unresolved or unstarted conditions. The output is a closeout record for the original attempt. Any new attempt requires a separately registered roster and custody record.

## Public rehearsal

The rehearsal used the full workload and the same scorer, recipe and decision rules. Its public namespace and domain are separate from sealed execution. The rehearsal verifies readiness of the submission and workflow. Sealed results require independent custody. [Rehearsal report](evidence/E01-G1-blind-ordering-v1-rehearsal.json)

| Sites | Conditions resolved | Ordering comparisons passed |
|---:|---:|---:|
| 126 | 150/150 | 98/100 |
| 168 | 150/150 | 100/100 |
| 336 | 150/150 | 100/100 |

In `small-1036`, the early null admitted the additional nominee `[1, 3, 4]` and failed both comparisons. The audit reproduced the report byte for byte. A simulated interruption retained the original denominator with 3 complete, 1 unresolved and 446 unstarted conditions. Checks also verified rejection of a second launch, a changed evaluator, and a namespace override for the public rehearsal. Both Release tests passed.
