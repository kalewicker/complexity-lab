# Motif confirmation with dependent window ranks

The first history calibration missed its false-confirmation gate when one shuffled layout persisted across all five scored windows. This follow-up adjusts the rank cutoff for a history while allowing dependence between window ranks. It keeps the fixed five-window schedule, the exact alias and observation gap, the same extractor, and the same three-support lifecycle policy. [Previous calibration](E01-F10-F18-confirmation-calibration.md) · [Registered protocol](../protocols/E01-F10-F18-dependent-confirmation-calibration.json)

## Confirmation rule

The Bonferroni partial-conjunction test for at least three non-null windows uses `min(1, 3 × p_(3))`, where `p_(3)` is the third-smallest of five window p-values. Suppose at most two windows depart from their marginal site-order nulls. There is then a fixed set of three true null windows. If three ranks fall below a cutoff, at least one is from this set, so the union bound gives a history error of at most three times the cutoff. The argument allows arbitrary dependence among the window ranks and requires a valid marginal permutation p-value for each true null window. [Benjamini and Heller, *Screening for Partial Conjunction Hypotheses*](https://www.math.tau.ac.il/~yekutiel/eBayes/BH%202008.pdf#page=4)

The registered history level is 0.10, which gives each distinct window a fixed cutoff of 1/30. With 99 permutations this admits ranks at most 3/100. The cutoff applies from the first checkpoint, including any early confirmation. Confirmation also requires the same frozen pattern to earn three distinct supports spanning at least two checkpoint intervals, with positive charged gain and checked placements. The alias retains the original rank and support ID. The bound concerns histories with at most two non-null windows overall. Candidate-specific error in histories containing several different real motifs remains open.

## Fresh calibration

Each of six populations contains 240 histories. Every scored fold uses a 6/1/3 split over 12 sites. Distinct folds have disjoint nuisance labels. A shared layout repeats the full ordering template with those new labels.

| Population | Scored layout schedule | Endpoint |
|---|---|---|
| Independent shuffled order | Five independently shuffled layouts | Any confirmation |
| Shared shuffled order | One shuffled layout across five windows | Any confirmation |
| Two plants | Two independent plants followed by three independently shuffled layouts | Any confirmation |
| Two plants with shared null layout | Two independent plants followed by one shuffled layout across the remaining three windows | Any confirmation |
| Independent plants | Five independently planted layouts | Exactly the target confirms |
| Shared plants | One planted layout across five windows | Exactly the target confirms |

The primary endpoint is confirmation by the fifth window. The report also records correct plant confirmations by the third window with the same cutoff. Each control allows at most 13 possible false confirmations, and each plant population requires at least 227 correct confirmations. Six one-sided exact binomial bounds allocate a family error of 0.05 across the six populations. Unresolved and unstarted histories count as possible false confirmations in controls and misses in plants. The two smoke histories per population have a separate seed namespace. The run reserves 7,200 scores and 712,800 permutation draws with one attempt per score.

```sh
python3 scripts/calibrate_confirmation.py --protocol dependent plan
python3 scripts/calibrate_confirmation.py --protocol dependent smoke build/f10-f18-dependent-smoke --evaluator build/release/clab-eval
python3 scripts/calibrate_confirmation.py --protocol dependent run build/f10-f18-dependent-v1 --evaluator build/release/clab-eval
python3 scripts/calibrate_confirmation.py audit build/f10-f18-dependent-v1
```

All 12 smoke histories resolved. The smoke roster included one missed independent plant and no control confirmations. Its audit reproduced the report exactly. Calibration covers the declared synthetic populations at one budget and the confirmation endpoint.

## Calibration result

All six registered populations passed, and all 1,440 histories resolved. The shared-plant population reached 228 detections, one above the acceptance count. Detection took more than three scored windows in 80 independent plants and 66 shared plants. [Run and audit summary](evidence/E01-F10-F18-dependent-confirmation-calibration-v1-summary.json) · [Per-history ledger](evidence/E01-F10-F18-dependent-confirmation-calibration-v1-histories.jsonl)

| Population | Confirmations by fifth window | One-sided rate bound |
|---|---:|---:|
| Independent shuffled order | 0/240 false | ≤1.98% |
| Shared shuffled order | 4/240 false | ≤4.87% |
| Two plants | 1/240 false | ≤2.82% |
| Two plants with shared null layout | 1/240 false | ≤2.82% |
| Independent plants | 238/240 correct | ≥96.45% |
| Shared plants | 228/240 correct | ≥90.56% |

A descriptive replay of the original 0.05 cutoff on these same traces gave six false confirmations in the shared-order control and three in the two-plant control with a shared null layout. Both plant populations confirmed in 240/240 histories at the original cutoff. The original cutoff also would have met the registered count limits on this fresh roster. The earlier failed calibration and the current result therefore reflect both the rank rule and differences between rosters.

The read-only audit reproduced the report byte for byte. A separate scan of archived traces and receipts rederived 1,440 outcomes, 7,200 ranks, and six confidence bounds. It verified 18,468 placements and 1,440 aliased folds. Both Release tests passed. Loss, retirement, reuse, and retention still need history-level calibration.

The follow-up measures those lifecycle endpoints after a fresh confirmation prefix. [Lifecycle calibration](E01-F10-F18-lifecycle-calibration.md)
