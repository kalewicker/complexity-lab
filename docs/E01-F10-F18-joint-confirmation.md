# Joint confirmation from mixed motif traces

The earlier two-motif lifecycle panel used separate traces to confirm the two motifs. This panel fits one frozen two-entry dictionary to the mixed training frames and scores the two definitions on held-out frames of the same trace. The fitter receives the full site sequence. Both label families are declared for the subsequent null test. Motif order and location come from fitting and placement. [Prior lifecycle panel](E01-F10-F18-multi-motif-lifecycle.md) · [Registered protocol](../protocols/E01-F10-F18-joint-confirmation.json)

## Conditional order test

Each fold has four training frames, one guard frame, and three test frames over 36 sites. The generator draws separate training and test layouts. Each declared six-label family occupies a contiguous block, and the blocks have at least one intervening site. A null family has a uniform order independent of its training order. Its assignment is held fixed across the three test frames. The null conditions on the training data, the held-out sites occupied by that family, and the complementary histories. This preserves the geometry and any planted order of the other family.

The dictionary must nominate one distinct-label definition within each family. A frozen width-`w` definition with a held-out match has exact tail `s / (6)_w`, where `s` is the number of contiguous width-`w` starts among the family's sites. At each such start the probability of the required ordered labels is `1 / (6)_w`, and each particular definition can occur at only one start in a permutation. No match gives tail one. The three test frames provide one order draw for this tail, even when all three contain a placement. The scorer also requires positive charged gain for the first entry over Huffman or the second entry over the first, respectively.

The v2 history takes at least three distinct folds for the same exact definition. Each fold must meet the fixed 1/30 cutoff, derived from the 0.10 Bonferroni partial-conjunction rule for three of five windows. If a family has at most two non-null folds, the probability of confirming it is at most 0.10 under valid marginal null tails. A false pair requires confirming both families, including that family. The argument allows dependence between folds and between family decisions. It concerns pair confirmation under these family and order nulls. [Dependence-aware history rule](E01-F10-F18-dependent-confirmation-calibration.md) · [Benjamini and Heller](https://www.math.tau.ac.il/~yekutiel/eBayes/BH%202008.pdf#page=4)

## Registered panel

Each of five populations has 240 histories with five scored folds. Shared templates reuse the separate training and test assignments across the specified folds while changing nuisance labels.

| Population | Evidence required |
|---|---|
| Independent null | Avoid pair confirmation when both orders are independently randomized. |
| Shared one-plant control | Avoid pair confirmation when A is planted and B uses a shared null template. |
| Two second-family plants | Avoid pair confirmation when A is planted and B has two plants followed by three shared null folds. |
| Independent paired plant | Confirm exactly the two planted definitions across independent layouts. |
| Shared paired plant | Confirm exactly the two planted definitions across shared layouts. |

The gate allows at most 13 possible false pairs in each control and requires at least 227 correct pairs in each plant population. Five one-sided exact bounds give simultaneous 95% coverage for the 10% false-pair ceiling and 90% sensitivity floor. Unresolved or unstarted histories count as adverse. Each fold gets one score attempt.

```sh
build/release/clab-eval --categorical-motif-dictionary-temporal-evidence 4 1 3 36 TRACE.cltr
python3 scripts/calibrate_joint_confirmation.py plan
python3 scripts/calibrate_joint_confirmation.py smoke build/f10-f18-joint-smoke --evaluator build/release/clab-eval
python3 scripts/calibrate_joint_confirmation.py run build/f10-f18-joint-v1 --evaluator build/release/clab-eval
python3 scripts/calibrate_joint_confirmation.py audit build/f10-f18-joint-v1
```

The opt-in scorer adds the two ordered patterns and their zero-based held-out `frame:site` placements to the existing temporal dictionary CSV fields. The smoke roster resolved all 10 histories and 50 folds, confirmed all four paired plants, and produced zero false pairs. The calibration assumes declared disjoint families and an independent held-out order draw under the null within each fold.

## Calibration result

All five populations passed. All 1,200 histories and 6,000 folds resolved. Both plant populations confirmed every target pair by the third scored fold. [Run and audit summary](evidence/E01-F10-F18-joint-confirmation-v1-summary.json) · [Per-history ledger](evidence/E01-F10-F18-joint-confirmation-v1-histories.jsonl)

| Population | Pair confirmations | One-sided rate bound |
|---|---:|---:|
| Independent null | 0/240 false | ≤1.91% |
| Shared one-plant control | 1/240 false | ≤2.74% |
| Two second-family plants | 0/240 false | ≤1.91% |
| Independent paired plant | 240/240 correct | ≥98.09% |
| Shared paired plant | 240/240 correct | ≥98.09% |

The one false pair was `shared_one_plant-056`. Its null family's random training order happened to match the separately drawn held-out order. All five folds reused that shared template, so the same chance match passed with tail 1/720 in every fold. The two-second-plant control confirmed only A in all 240 histories.

The read-only audit reproduced the report byte for byte. A separate raw trace audit checked 23,067 placements, reproduced all 12,000 conditional tails by enumerating the compatible orders, and reproduced the confirmation outcomes and five confidence bounds. The earlier two-motif lifecycle report also reproduced byte for byte, and both Release tests passed.

The result covers order confirmation for declared disjoint families with independently drawn held-out null orders. It leaves learned family membership, nulls that share the training order, and later lifecycle probes following joint admission uncalibrated.

The lifecycle follow-up carries the confirmed definitions into later mixed probes and checks stale copies and unconfirmed candidates. [Joint lifecycle calibration](E01-F10-F18-joint-lifecycle.md)
