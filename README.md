# Complexity Lab

A C++20 trace reader, writer and tier-0 evaluator for the first implementation slice of the revised complexity-growth program. The evaluator takes recorded observations as input. It reports size, type frequencies, entropy, activity, recurrence and byte-RLE diagnostics.

G0 passed on Linux x86-64, Linux arm64, and macOS arm64. The CLTR 1.0 wire contract is frozen. [Audit and scope](docs/G0-closeout.md)

## Build and run

From this directory, with CMake 3.24 or later, a C++20 compiler, Make, and Python 3.9 or later for tests. The inspector uses system CommonCrypto on macOS and OpenSSL's Crypto development library on Linux.

```sh
cmake --preset release
cmake --build --preset release --parallel
ctest --preset release
build/release/clab-fixture build/demo
build/release/clab-inspect build/demo/trace.cltr
build/release/clab-inspect --index build/demo/trace.cltr
build/release/clab-inspect --metadata build/demo/trace.cltr
build/release/clab-eval build/demo/trace.cltr
build/release/clab-eval --categorical-baselines build/demo/trace.cltr
build/release/clab-eval --categorical-iid build/demo/trace.cltr
build/release/clab-eval --categorical-compare build/demo/trace.cltr
build/release/clab-eval --categorical-heldout 4 1 4 build/demo/trace.cltr
build/release/clab-eval --categorical-temporal 2 1 2 2 build/demo/trace.cltr
build/release/clab-eval --categorical-motif build/demo/trace.cltr
build/release/clab-eval --categorical-motif-dictionary build/demo/trace.cltr
build/release/clab-eval --categorical-motif-dictionary-heldout 4 1 4 build/demo/trace.cltr
build/release/clab-eval --categorical-motif-dictionary-temporal 2 1 2 4 build/demo/trace.cltr
build/release/clab-eval --categorical-motif-dictionary-site-permutation 2 1 2 4 19 42 build/demo/trace.cltr
build/release/clab-eval --categorical-motif-heldout 4 1 4 build/demo/trace.cltr
build/release/clab-eval --categorical-motif-temporal 2 1 2 4 build/demo/trace.cltr
build/release/clab-eval --categorical-motif-permutation 2 1 2 4 19 42 build/demo/trace.cltr
build/release/clab-eval --categorical-motif-site-permutation 2 1 2 4 19 42 build/demo/trace.cltr
build/release/clab-eval --list-metrics
build/release/clab-eval --plan-metrics --metric state.shannon_bits_per_symbol.v1
build/release/clab-eval --metric state.shannon_bits_per_symbol.v1 build/demo/trace.cltr
build/release/clab-eval --cache-dir build/eval-cache build/demo/trace.cltr
```

Choose a fresh directory for each fixture run. For traces containing checkpoint references, `clab-inspect --checkpoints TRACE.cltr` lists their format, size and SHA-256. Use `clab-inspect --verify-checkpoint SEQUENCE CHECKPOINT_FILE TRACE.cltr` to compare one reference against a local file. The demo records a tiny Rule 90 world under a five-sweep cap. Use `clab-fixture --scenario wall-cap NEW_OUTPUT_DIRECTORY` to exercise the watchdog, or `--scenario crash` to exercise a worker failure. In either case, the parent writes one terminal row to `status.csv`. Its trace path is relative to the output directory. For an incomplete trace, use `clab-inspect --recover-prefix` on that path. The initial configure fetches the pinned MIT-licensed nlohmann/json 3.11.3 header and verifies its SHA-256. For an offline configure, set `-DCLAB_JSON_HEADER=/path/to/json.hpp` to a verified copy. The evaluator needs only a trace at runtime.

The [candidate G1 profile](docs/G1-candidate-profile.md) specifies supported categorical motif definition bits and the required calibration and blind checks. [Current G1 evidence](docs/G1-status.md)

## Cross-platform conformance

Run `scripts/check-conformance.sh` to build Release, ASan/UBSan and the substrate-free evaluator in a fresh directory under `build/`. The script installs the evaluator-only build, runs the external CMake consumer and checks the installed CLIs against independent fixtures. It uses Clang for the sanitizer build. Set `CLAB_SANITIZER_CXX` to choose a different compatible compiler.

The [E00 conformance workflow](.github/workflows/conformance.yml) runs the script on Linux x86-64, Linux arm64 and macOS arm64. The [protocol](protocols/E00-conformance.json) defines the scope and acceptance checks.

## Install without substrates

```sh
cmake --preset offline-evaluator
cmake --build --preset offline-evaluator --parallel
ctest --preset offline-evaluator
cmake --install build/offline-evaluator --prefix build/install
cmake -S tests/consumer -B build/consumer -DCMAKE_PREFIX_PATH="$PWD/build/install"
cmake --build build/consumer
build/consumer/consumer build/external.cltr
python3 tests/independent.py --eval build/install/bin/clab-eval --inspect build/install/bin/clab-inspect
```

Applications can link to `clab::trace` and `clab::evaluator` through `find_package(CLab CONFIG REQUIRED)`. Custom providers can implement the observation interface or emit the documented binary format.

For attributed relational traces, `clab-inspect --metadata` lists the schema and `clab-inspect --attributes` lists the slots.

- [CLTR 1.0 format and metric definitions](docs/cltr-v1.md)
- [Initial verification protocol](protocols/E00-initial.json)
- [Initial verification](docs/E00-initial-results.md)
- [Relational snapshot and index verification](docs/E00-relational-results.md)
- [Detailed event and checkpoint reference verification](docs/E00-events-results.md)
- [Checkpoint target verification](docs/E00-checkpoint-target-results.md)
- [Worker watchdog and crash reconciliation](docs/E00-worker-results.md)
- [Tier-0 structural fixture checks](docs/E01-tier0-fixtures.md)
- [G1 evaluator validation status](docs/G1-status.md)
- [F08 held-out dependence with a measured driver](docs/E01-F08-passive-dependence.md)
- [F08 driver-conditional permutation calibration](docs/E01-F08-dependence-calibration.md)
- [F08 sensitivity to driver measurement error](docs/E01-F08-noisy-driver.md)
- [F09/F16 supported depth in authored motif compositions](docs/E01-F09-F16-composition.md)
- [F09 training-only composition discovery](docs/E01-F09-learned-composition.md)
- [F09 composition permutation calibration](docs/E01-F09-composition-calibration.md)
- [F09 histogram-coded composition residuals](docs/E01-F09-residual-code-ablation.md)
- [F09 fresh calibration of the selectable composition code](docs/E01-F09-selectable-calibration.md)
- [F10/F18 exact motif history across observation gaps](docs/E01-F10-F18-motif-history.md)
- [F10/F18 history from held-out motif extraction](docs/E01-F10-F18-extractor-history.md)
- [F10/F18 history-level confirmation calibration](docs/E01-F10-F18-confirmation-calibration.md)
- [F10/F18 confirmation with dependent window ranks](docs/E01-F10-F18-dependent-confirmation-calibration.md)
- [F10/F18 loss, retirement, reuse, and retention calibration](docs/E01-F10-F18-lifecycle-calibration.md)
- [F10/F18 lifecycle with motif-specific coverage](docs/E01-F10-F18-multi-motif-lifecycle.md)
- [F10/F18 joint confirmation from mixed motif traces](docs/E01-F10-F18-joint-confirmation.md)
- [F10/F18 lifecycle after joint motif confirmation](docs/E01-F10-F18-joint-lifecycle.md)
- [F11 categorical label invariance](docs/E01-F11-categorical-relabeling.md)
- [F12 common view for rectangular lattices](docs/E01-F12-rectangular-lattice.md)
- [F13 common view for graph-encoded hyperedges](docs/E01-F13-hyperedge-gadgets.md)
- [F14 field precision and grid refinement](docs/E01-F14-field-precision.md)
- [F14 field quantization and code cost ablation](docs/E01-F14-field-quantization-ablation.md)
- [F19 trace failures and unavailable scores](docs/E01-F19-trace-availability.md)
- [F21 high-cardinality context development fixture](docs/E01-F21-context-cardinality.md)
- [F21 history pooling diagnosis](docs/E01-F21-history-pooling.md)
- [F23 deterministic transport invariance](docs/E01-F23-transport-invariance.md)
- [One-step categorical context prediction](docs/E01-T09-categorical-context.md)
- [Categorical context prediction from a trace](docs/E01-T09-context-trace.md)
- [One- and four-step categorical forecasts](docs/E01-T09-context-horizon.md)
- [Predictive-state occupancy for categorical contexts](docs/E01-T09-context-states.md)
- [Predictive-state threshold calibration](docs/E01-T09-context-state-calibration.md)
- [Baseline-adjusted predictive-state entropy](docs/E01-T09-context-baseline-adjustment.md)
- [Joint predictive-gain and excess-entropy calibration](docs/E01-T09-context-gain-calibration.md)
- [Context training-budget and horizon ablation](docs/E01-T09-context-budget-horizon.md)
- [Context suffix-depth ablation](docs/E01-T09-context-depth-ablation.md)
- [Typed trace provenance verification](docs/E00-provenance-results.md)
- [Relational attribute verification](docs/E00-attributes-results.md)
- [Tier-0 metric registry verification](docs/E01-registry-results.md)
- [Tier-0 dependency plan verification](docs/E01-dependencies-results.md)
- [Persistent histogram cache verification](docs/E01-histogram-cache-results.md)
- [Exact categorical baseline codes](docs/E01-categorical-codes.md)
- [Exact categorical IID code](docs/E01-categorical-iid.md)
- [Categorical baseline family comparison](docs/E01-baseline-comparison.md)
- [Frozen categorical held-out evaluation](docs/E01-categorical-heldout.md)
- [Temporal categorical held-out evaluation](docs/E01-categorical-temporal.md)
- [Exact categorical motif dictionary](docs/E01-categorical-motif.md)
- [Two-entry categorical motif dictionary](docs/E01-categorical-motif-dictionary.md)
- [Held-out two-entry dictionary](docs/E01-categorical-motif-dictionary-heldout.md)
- [Temporal transfer of a two-entry dictionary](docs/E01-categorical-motif-dictionary-temporal.md)
- [Shared-site permutation test for the second entry](docs/E01-categorical-motif-dictionary-site-permutation.md)
- [Second-entry shared-site calibration design and results](docs/E01-categorical-motif-dictionary-site-calibration.md)
- [Anchored permutation test for the second entry](docs/E01-categorical-motif-dictionary-anchored-permutation.md)
- [Anchored second-entry calibration design and results](docs/E01-categorical-motif-dictionary-anchored-calibration.md)
- [Anchored dictionary-size ablation](docs/E01-categorical-motif-dictionary-ablation.md)
- [Matched repetition and motif growth design and results](docs/E01-categorical-repetition-growth.md)
- [Conditional support for a second motif](docs/E01-categorical-repetition-conditional-support.md)
- [Frozen categorical motif transfer](docs/E01-categorical-motif-heldout.md)
- [Temporal categorical motif transfer](docs/E01-categorical-motif-temporal.md)
- [Temporal motif permutation test](docs/E01-categorical-motif-permutation.md)
- [Temporal motif test preserving site histories](docs/E01-categorical-motif-site-permutation.md)
- [Shared-site motif calibration design and results](docs/E01-categorical-motif-site-calibration.md)
- [Synthetic motif calibration design and results](docs/E01-categorical-motif-calibration.md)
