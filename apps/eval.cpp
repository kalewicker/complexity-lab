#include <clab/categorical_code.hpp>
#include <clab/categorical_heldout.hpp>
#include <clab/categorical_motif.hpp>
#include <clab/categorical_temporal.hpp>
#include <clab/evaluator.hpp>
#include <clab/histogram_cache.hpp>
#include <clab/trace.hpp>

#include <algorithm>
#include <charconv>
#include <iomanip>
#include <iostream>
#include <limits>
#include <locale>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace {
void csv_text(std::ostream& out, std::string_view value) {
    out << '"';
    for (auto ch : value) {
        if (ch == '"') {
            out << '"';
        }
        out << ch;
    }
    out << '"';
}

const char* status_name(clab::MetricStatus status) {
    switch (status) {
    case clab::MetricStatus::valid: return "valid";
    case clab::MetricStatus::unsupported: return "unsupported";
    case clab::MetricStatus::insufficient_data: return "insufficient_data";
    case clab::MetricStatus::budget_exceeded: return "budget_exceeded";
    }
    throw std::logic_error("unknown metric status");
}

int usage() {
    std::cerr << "usage: clab-eval [--metric ID]... [--cache-dir DIRECTORY] TRACE.cltr\n"
              << "       clab-eval --list-metrics\n"
              << "       clab-eval --plan-metrics [--metric ID]...\n"
              << "       clab-eval --categorical-baselines TRACE.cltr\n"
              << "       clab-eval --categorical-iid TRACE.cltr\n"
              << "       clab-eval --categorical-context TRAIN GUARD TEST SITE ALPHABET DEPTH TRACE.cltr\n"
              << "       clab-eval --categorical-context-horizon TRAIN GUARD TEST SITE ALPHABET DEPTH HORIZON TRACE.cltr\n"
              << "       clab-eval --categorical-context-states TRAIN GUARD TEST SITE ALPHABET DEPTH HORIZON JS_MILLIBITS TRACE.cltr\n"
              << "       clab-eval --categorical-context-adjustment TRAIN GUARD TEST SITE ALPHABET DEPTH HORIZON JS_MILLIBITS TRACE.cltr\n"
              << "       clab-eval --categorical-compare TRACE.cltr\n"
              << "       clab-eval --categorical-motif TRACE.cltr\n"
              << "       clab-eval --categorical-motif-dictionary TRACE.cltr\n"
              << "       clab-eval --categorical-motif-heldout TRAIN GUARD TEST TRACE.cltr\n"
              << "       clab-eval --categorical-motif-dictionary-heldout TRAIN GUARD TEST TRACE.cltr\n"
              << "       clab-eval --categorical-motif-dictionary-temporal TRAIN GUARD TEST SITES TRACE.cltr\n"
              << "       clab-eval --categorical-motif-dictionary-site-permutation TRAIN GUARD TEST SITES DRAWS SEED TRACE.cltr\n"
              << "       clab-eval --categorical-motif-dictionary-anchored-permutation TRAIN GUARD TEST SITES ANCHOR_START ANCHOR_WIDTH DRAWS SEED TRACE.cltr\n"
              << "       clab-eval --categorical-motif-dictionary-temporal-evidence TRAIN GUARD TEST SITES TRACE.cltr\n"
              << "       clab-eval --categorical-heldout TRAIN GUARD TEST TRACE.cltr\n"
              << "       clab-eval --categorical-motif-temporal TRAIN GUARD TEST SITES TRACE.cltr\n"
              << "       clab-eval --categorical-motif-permutation TRAIN GUARD TEST SITES DRAWS SEED TRACE.cltr\n"
              << "       clab-eval --categorical-motif-site-permutation TRAIN GUARD TEST SITES DRAWS SEED TRACE.cltr\n"
              << "       clab-eval --categorical-motif-site-evidence TRAIN GUARD TEST SITES DRAWS SEED TRACE.cltr\n"
              << "       clab-eval --categorical-temporal TRAIN GUARD TEST SITES TRACE.cltr\n";
    return 2;
}

void checked_flush(std::ostream& out) {
    out.flush();
    if (!out) {
        throw clab::Error(clab::ErrorCode::io, "CSV output failed");
    }
}

enum class CategoricalReport { baselines, iid, comparison };

void report_categorical_baselines(clab::TraceReader& trace, std::ostream& out, CategoricalReport mode) {
    const bool compare = mode == CategoricalReport::comparison;
    out.imbue(std::locale::classic());
    out << "run_id,sequence,work,encoding,exact,symbol_count,code_id,"
           "header_bits,model_bits,data_bits,total_bits,status";
    if (compare) {
        out << ",family_bits,comparison_status,selected";
    }
    out << '\n';
    const auto write_row = [&](std::string_view code_id, const clab::ObservationRecord* record,
                               std::size_t count, std::optional<clab::CodeLength> length,
                               clab::MetricStatus status,
                               clab::MetricStatus comparison_status = clab::MetricStatus::unsupported,
                               bool selected = false) {
        const auto& meta = trace.metadata();
        csv_text(out, meta.run_id);
        out << ',';
        if (record) {
            out << record->stamp.sequence << ',' << record->stamp.work;
        } else {
            out << ',';
        }
        out << ',';
        csv_text(out, meta.encoding);
        out << ',' << (meta.exact ? "true" : "false") << ',';
        if (record) {
            out << count;
        }
        out << ',' << code_id << ',';
        if (length) {
            out << length->header_bits << ',' << length->model_bits << ',' << length->data_bits
                << ',' << length->total_bits();
        } else {
            out << ",,,";
        }
        out << ',' << status_name(status);
        if (compare) {
            out << ',' << clab::categorical_family_bits << ',' << status_name(comparison_status)
                << ',' << (selected ? "true" : "false");
        }
        out << '\n';
    };

    bool saw_categorical = false;
    while (const auto record = trace.next()) {
        const auto* snapshot = std::get_if<clab::Snapshot>(&record->payload);
        if (!snapshot) {
            continue;
        }
        saw_categorical = true;
        const auto symbols = snapshot->symbols();
        if (compare) {
            const auto result = clab::compare_categorical(symbols);
            const auto comparison_status = result.winner ? clab::MetricStatus::valid
                                                         : clab::MetricStatus::budget_exceeded;
            for (const auto& candidate : result.candidates) {
                write_row(clab::categorical_family_id(candidate.family), &*record, symbols.size(),
                          candidate.length,
                          candidate.length ? clab::MetricStatus::valid : clab::MetricStatus::budget_exceeded,
                          comparison_status, result.winner && result.winner->family == candidate.family);
            }
            continue;
        }
        const auto report = [&](std::string_view id, const auto& encode) {
            try {
                const auto encoded = encode(symbols);
                write_row(id, &*record, symbols.size(), encoded.length, clab::MetricStatus::valid);
            } catch (const clab::Error& error) {
                if (error.code() != clab::ErrorCode::limit) {
                    throw;
                }
                write_row(id, &*record, symbols.size(), std::nullopt, clab::MetricStatus::budget_exceeded);
            }
        };
        if (mode == CategoricalReport::iid) {
            report(clab::categorical_iid_code_id,
                   [](auto input) { return clab::encode_categorical_iid(input); });
        } else {
            for (const auto code : clab::categorical_codes) {
                report(clab::categorical_code_id(code),
                       [code](auto input) { return clab::encode_categorical(input, code); });
            }
        }
    }
    if (!saw_categorical) {
        if (mode != CategoricalReport::iid) {
            for (const auto code : clab::categorical_codes) {
                write_row(clab::categorical_code_id(code), nullptr, 0, std::nullopt,
                          clab::MetricStatus::unsupported);
            }
        }
        if (mode != CategoricalReport::baselines) {
            write_row(clab::categorical_iid_code_id, nullptr, 0, std::nullopt, clab::MetricStatus::unsupported);
        }
    }
    checked_flush(out);
}

void write_motif_snapshot_prefix(std::ostream& out, const clab::Metadata& meta,
                                 const clab::ObservationRecord* record, std::size_t count,
                                 const clab::CategoricalWinner* baseline) {
    csv_text(out, meta.run_id);
    out << ',';
    if (record) {
        out << record->stamp.sequence << ',' << record->stamp.work;
    } else {
        out << ',';
    }
    out << ',';
    csv_text(out, meta.encoding);
    out << ',' << (meta.exact ? "true" : "false") << ',';
    if (record) {
        out << count;
    }
    out << ',';
    if (baseline) {
        out << clab::categorical_family_id(baseline->family) << ',' << baseline->encoded.length.total_bits();
    } else {
        out << ',';
    }
}

template <typename Compare, typename Write>
void report_motif_snapshots(clab::TraceReader& trace, std::ostream& out, Compare compare, Write write_row) {
    bool saw_categorical = false;
    while (const auto record = trace.next()) {
        const auto* snapshot = std::get_if<clab::Snapshot>(&record->payload);
        if (!snapshot) {
            continue;
        }
        saw_categorical = true;
        const auto symbols = snapshot->symbols();
        try {
            const auto result = compare(symbols, {});
            write_row(&*record, symbols.size(), &result, "");
        } catch (const clab::Error& error) {
            if (error.code() != clab::ErrorCode::limit) {
                throw;
            }
            write_row(&*record, symbols.size(), nullptr, "budget_exceeded");
        }
    }
    if (!saw_categorical) {
        write_row(nullptr, 0, nullptr, "unsupported");
    }
    checked_flush(out);
}

void report_categorical_motifs(clab::TraceReader& trace, std::ostream& out) {
    out.imbue(std::locale::classic());
    out << "run_id,sequence,work,encoding,exact,symbol_count,baseline_id,baseline_bits,motif_id,"
           "motif_width,occurrences,header_bits,model_bits,placement_bits,residual_bits,total_bits,"
           "gain_bits,selected,status\n";
    const auto write_row = [&](const clab::ObservationRecord* record, std::size_t count,
                               const clab::CategoricalMotifComparison* result, std::string_view status) {
        write_motif_snapshot_prefix(out, trace.metadata(), record, count, result ? &result->baseline : nullptr);
        out << ',' << clab::categorical_motif_code_id << ',';
        if (result && result->motif) {
            const auto& motif = *result->motif;
            const auto& length = motif.encoded.length;
            const auto gain = static_cast<std::int64_t>(result->baseline.encoded.length.total_bits())
                              - static_cast<std::int64_t>(length.total_bits());
            out << motif.pattern.size() << ',' << motif.placements.size() << ',' << length.header_bits
                << ',' << length.model_bits << ',' << motif.placement_bits << ','
                << length.data_bits - motif.placement_bits << ',' << length.total_bits() << ',' << gain;
        } else {
            out << ",,,,,,,";
        }
        const auto row_status = result ? (result->motif ? "valid" : "no_motif") : status;
        out << ',' << (result && result->improves_baseline() ? "true" : "false") << ',' << row_status << '\n';
    };
    report_motif_snapshots(trace, out, clab::compare_categorical_motif, write_row);
}

void report_categorical_motif_dictionary(clab::TraceReader& trace, std::ostream& out) {
    out.imbue(std::locale::classic());
    out << "run_id,sequence,work,encoding,exact,symbol_count,baseline_id,baseline_bits,dictionary_id,"
           "single_bits,single_model_bits,dictionary_bits,header_bits,model_bits,placement_bits,residual_bits,"
           "first_occurrences,second_occurrences,gain_vs_single_bits,gain_vs_baseline_bits,"
           "selected_entries,selected_definition_bits,status\n";
    const auto write_row = [&](const clab::ObservationRecord* record, std::size_t count,
                               const clab::CategoricalMotifDictionaryComparison* result, std::string_view status) {
        write_motif_snapshot_prefix(out, trace.metadata(), record, count, result ? &result->single.baseline : nullptr);
        out << ',' << clab::categorical_motif_dictionary_code_id;
        const auto* single = result && result->single.motif ? &*result->single.motif : nullptr;
        if (single) {
            out << ',' << single->encoded.length.total_bits() << ',' << single->encoded.length.model_bits;
        } else {
            out << ",,";
        }
        const auto* dictionary = result && result->dictionary ? &*result->dictionary : nullptr;
        if (dictionary) {
            const auto& length = dictionary->encoded.length;
            const auto total = static_cast<std::int64_t>(length.total_bits());
            const auto single_bits = static_cast<std::int64_t>(single->encoded.length.total_bits());
            const auto baseline = static_cast<std::int64_t>(result->single.baseline.encoded.length.total_bits());
            out << ',' << total << ',' << length.header_bits << ',' << length.model_bits << ','
                << dictionary->placement_bits << ',' << length.data_bits - dictionary->placement_bits << ','
                << dictionary->entries[0].placements.size() << ',' << dictionary->entries[1].placements.size()
                << ',' << single_bits - total << ',' << baseline - total;
        } else {
            out << ",,,,,,,,,";
        }
        if (!result) {
            out << ",,";
        } else if (result->selects_dictionary()) {
            out << ",2," << dictionary->encoded.length.model_bits;
        } else if (result->single.improves_baseline()) {
            out << ",1," << single->encoded.length.model_bits;
        } else {
            out << ",0,0";
        }
        const auto row_status = result ? (dictionary ? "valid" : single ? "no_second_motif" : "no_motif") : status;
        out << ',' << row_status << '\n';
    };
    report_motif_snapshots(trace, out, clab::compare_categorical_motif_dictionary, write_row);
}

template <typename UInt = std::size_t>
std::optional<UInt> parse_unsigned(std::string_view input) {
    UInt value{};
    const auto end = input.data() + input.size();
    const auto parsed = std::from_chars(input.data(), end, value);
    if (parsed.ec != std::errc{} || parsed.ptr != end) {
        return std::nullopt;
    }
    return value;
}

struct HeldOutSplit {
    std::size_t training, guard, test;
};

enum class HeldOutModel { huffman, motif, dictionary };

constexpr std::string_view dictionary_cost_columns =
    "baseline_id,model_bits,test_header_bits,placement_bits,residual_bits,test_bits,"
    "first_occurrences,second_occurrences,first_model_bits,first_test_bits,baseline_model_bits,"
    "baseline_test_bits,conditional_gain_vs_first_bits,charged_gain_vs_first_bits,"
    "conditional_gain_vs_baseline_bits,charged_gain_vs_baseline_bits";

struct ModelAndTestBits {
    std::uint64_t model, test;
};

void write_dictionary_costs(std::ostream& out, const clab::CodeLength& test, std::uint64_t model_bits,
                            std::uint64_t placement_bits, std::array<std::uint64_t, 2> occurrences,
                            ModelAndTestBits first, ModelAndTestBits baseline) {
    const auto pair_test = test.total_bits();
    const auto gain = [pair_test](ModelAndTestBits other) {
        return static_cast<std::int64_t>(other.test) - static_cast<std::int64_t>(pair_test);
    };
    const auto charged = [model_bits, &gain](ModelAndTestBits other) {
        return gain(other) + static_cast<std::int64_t>(other.model) - static_cast<std::int64_t>(model_bits);
    };
    out << model_bits << ',' << test.header_bits << ',' << placement_bits << ','
        << test.data_bits - placement_bits << ',' << pair_test << ',' << occurrences[0] << ',' << occurrences[1]
        << ',' << first.model << ',' << first.test << ',' << baseline.model << ',' << baseline.test
        << ',' << gain(first) << ',' << charged(first) << ',' << gain(baseline) << ',' << charged(baseline);
}

void write_dictionary_baseline_only(std::ostream& out, ModelAndTestBits baseline) {
    out << ",,,,,,,,," << baseline.model << ',' << baseline.test << ",,,,";
}

void write_dictionary_heldout(std::ostream& out, std::span<const clab::TypeId> training,
                               std::span<const clab::TypeId> test, std::uint64_t baseline_model,
                               std::uint64_t baseline_test) {
    const auto dictionary = clab::FrozenCategoricalMotifDictionary::fit(training);
    if (!dictionary) {
        write_dictionary_baseline_only(out, {baseline_model, baseline_test});
        out << ",no_training_dictionary\n";
        return;
    }
    const auto pair_frame = dictionary->encode(test);
    const auto first_frame = dictionary->first_entry().encode(test);
    write_dictionary_costs(out, pair_frame.encoded.length, dictionary->model_code().length.total_bits(),
                           pair_frame.placement_bits,
                           {pair_frame.entries[0].placements.size(), pair_frame.entries[1].placements.size()},
                           {dictionary->first_entry().model_code().length.total_bits(),
                            first_frame.code.length.total_bits()},
                           {baseline_model, baseline_test});
    out << ",valid\n";
}

void report_heldout(clab::TraceReader& trace, std::ostream& out, HeldOutSplit split, HeldOutModel model) {
    out.imbue(std::locale::classic());
    out << "run_id,sequence,work,encoding,exact,symbol_count,train_symbols,guard_symbols,test_symbols,code_id,";
    if (model == HeldOutModel::dictionary) {
        out << dictionary_cost_columns << ",status\n";
    } else if (model == HeldOutModel::motif) {
        out << "baseline_id,model_bits,test_header_bits,placement_bits,residual_bits,test_bits,occurrences,"
               "baseline_model_bits,baseline_test_bits,conditional_gain_bits,charged_gain_bits,status\n";
    } else {
        out << "model_bits,test_header_bits,test_data_bits,test_bits,raw_bits,unseen_symbols,"
               "conditional_gain_bits,charged_gain_bits,status\n";
    }
    const auto code_id = model == HeldOutModel::dictionary ? clab::categorical_frozen_dictionary_code_id
                       : model == HeldOutModel::motif ? clab::categorical_frozen_motif_code_id
                                                     : clab::categorical_frozen_code_id;
    const auto minimum = clab::checked_add(clab::checked_add(split.training, split.guard), split.test);
    bool saw_categorical = false;
    const auto write_prefix = [&](const clab::ObservationRecord* record, std::size_t count) {
        const auto& meta = trace.metadata();
        csv_text(out, meta.run_id);
        out << ',';
        if (record) {
            out << record->stamp.sequence << ',' << record->stamp.work;
        } else {
            out << ',';
        }
        out << ',';
        csv_text(out, meta.encoding);
        out << ',' << (meta.exact ? "true" : "false") << ',';
        if (record) {
            out << count;
        }
        out << ',' << split.training << ',' << split.guard << ',' << split.test << ','
            << code_id << ',';
        if (model != HeldOutModel::huffman) {
            out << clab::categorical_frozen_code_id << ',';
        }
    };
    const auto write_missing = [&](std::string_view status) {
        const auto blanks = model == HeldOutModel::dictionary ? ",,,,,,,,,,,,,,,"
                          : model == HeldOutModel::motif ? ",,,,,,,,,," : ",,,,,,,,";
        out << blanks << status << '\n';
    };
    while (const auto record = trace.next()) {
        const auto* snapshot = std::get_if<clab::Snapshot>(&record->payload);
        if (!snapshot) {
            continue;
        }
        saw_categorical = true;
        const auto symbols = snapshot->symbols();
        write_prefix(&*record, symbols.size());
        if (symbols.size() < minimum) {
            write_missing("insufficient_data");
            continue;
        }
        try {
            const auto training = symbols.first(split.training);
            const auto test = symbols.subspan(split.training + split.guard, split.test);
            if (model != HeldOutModel::huffman && test.size() > clab::categorical_iid_symbol_limit) {
                write_missing("budget_exceeded");
                continue;
            }
            const auto fitted = clab::FrozenCategoricalModel::fit(training);
            const auto encoded = fitted.encode(test);
            const auto model_bits = fitted.model_code().length.total_bits();
            const auto test_bits = encoded.code.length.total_bits();
            if (model == HeldOutModel::dictionary) {
                write_dictionary_heldout(out, training, test, model_bits, test_bits);
                continue;
            }
            if (model == HeldOutModel::motif) {
                const auto dictionary = clab::FrozenCategoricalMotif::fit(training);
                if (!dictionary) {
                    out << ",,,,,," << model_bits << ',' << test_bits << ",,,no_training_motif\n";
                    continue;
                }
                const auto motif_test = dictionary->encode(test);
                const auto motif_model_bits = dictionary->model_code().length.total_bits();
                const auto& test_length = motif_test.code.length;
                const auto conditional = static_cast<std::int64_t>(test_bits)
                                       - static_cast<std::int64_t>(test_length.total_bits());
                const auto charged = conditional + static_cast<std::int64_t>(model_bits)
                                   - static_cast<std::int64_t>(motif_model_bits);
                out << motif_model_bits << ',' << test_length.header_bits << ',' << motif_test.placement_bits
                    << ',' << test_length.data_bits - motif_test.placement_bits << ',' << test_length.total_bits()
                    << ',' << motif_test.placements.size() << ',' << model_bits << ',' << test_bits
                    << ',' << conditional << ',' << charged << ",valid\n";
                continue;
            }
            // The raw comparator uses the same length frame and external family choice.
            const auto raw_bits = clab::checked_add(encoded.code.length.header_bits,
                                                    clab::checked_multiply(test.size(), 32));
            const auto conditional_gain = static_cast<std::int64_t>(raw_bits) - static_cast<std::int64_t>(test_bits);
            const auto charged_gain = conditional_gain - static_cast<std::int64_t>(model_bits);
            out << model_bits << ',' << encoded.code.length.header_bits << ','
                << encoded.code.length.data_bits << ',' << test_bits << ',' << raw_bits << ','
                << encoded.unseen_symbols << ',' << conditional_gain << ',' << charged_gain << ",valid\n";
        } catch (const clab::Error& error) {
            if (error.code() != clab::ErrorCode::limit) {
                throw;
            }
            write_missing("budget_exceeded");
        }
    }
    if (!saw_categorical) {
        write_prefix(nullptr, 0);
        write_missing("unsupported");
    }
    checked_flush(out);
}


template <typename Result>
void write_temporal_prefix(std::ostream& out, const clab::Metadata& meta, clab::TemporalCategoricalSplit split,
                           const Result& result, std::string_view code_id, std::string_view cost_columns) {
    out.imbue(std::locale::classic());
    out << std::setprecision(std::numeric_limits<double>::max_digits10)
        << "run_id,encoding,time_unit,exact,code_id,train_snapshots,guard_snapshots,test_snapshots,sites,"
           "train_seen,guard_seen,test_seen,train_end_sequence,train_end_work,train_end_time,"
           "test_start_sequence,test_start_work,test_start_time,test_end_sequence,test_end_work,"
           "test_end_time," << cost_columns << ",status,reason\n";
    csv_text(out, meta.run_id);
    out << ',';
    csv_text(out, meta.encoding);
    out << ',';
    csv_text(out, meta.time_unit);
    out << ',' << (meta.exact ? "true" : "false") << ',' << code_id
        << ',' << split.train_snapshots << ',' << split.guard_snapshots << ',' << split.test_snapshots
        << ',' << split.sites << ',' << result.train_seen << ',' << result.guard_seen << ',' << result.test_seen;
    for (const auto& stamp : {result.train_end, result.test_start, result.test_end}) {
        out << ',';
        if (stamp) {
            out << stamp->sequence << ',' << stamp->work << ',' << stamp->simulated_time;
        } else {
            out << ",,";
        }
    }
}

void report_temporal(clab::TraceReader& trace, std::ostream& out, clab::TemporalCategoricalSplit split) {
    const auto result = clab::score_categorical_temporal(trace, split);
    write_temporal_prefix(out, trace.metadata(), split, result, clab::categorical_frozen_code_id,
                          "model_bits,test_header_bits,test_data_bits,test_bits,raw_bits,"
                          "unseen_symbols,conditional_gain_bits,charged_gain_bits");
    if (const auto& costs = result.costs) {
        const auto model = costs->model.length.total_bits();
        const auto test = clab::checked_add(costs->test_header_bits, costs->test_data_bits);
        const auto gain = static_cast<std::int64_t>(costs->raw_bits) - static_cast<std::int64_t>(test);
        out << ',' << model << ',' << costs->test_header_bits << ',' << costs->test_data_bits
            << ',' << test << ',' << costs->raw_bits << ',' << costs->unseen_symbols
            << ',' << gain << ',' << gain - static_cast<std::int64_t>(model);
    } else {
        out << ",,,,,,,,";
    }
    out << ',' << status_name(result.status) << ',' << result.reason << '\n';
    checked_flush(out);
}

void report_context(clab::TraceReader& trace, std::ostream& out, clab::TemporalCategoricalContextSplit split,
                    std::size_t alphabet_size, std::size_t maximum_depth, std::optional<std::size_t> horizon,
                    std::optional<std::size_t> state_threshold, bool report_adjustment) {
    const auto result = clab::score_categorical_context_temporal(trace, split, alphabet_size, maximum_depth,
                                                                 horizon.value_or(1), state_threshold);
    const clab::TemporalCategoricalSplit window{split.train_snapshots, split.guard_snapshots, split.test_snapshots, 1};
    std::string columns = horizon ? "horizon," : "";
    columns += "site,alphabet_size,maximum_depth,scored_symbols,fitted_period,iid_bits,"
               "persistence_bits,periodic_bits,context_bits,gain_bits_per_symbol,context_depth_counts";
    if (state_threshold) {
        columns += ",state_js_millibits,supported_contexts,trained_states,known_targets,unknown_targets,"
                   "unknown_fraction,known_state_entropy_bits,state_target_counts";
    }
    if (report_adjustment) {
        columns += ",simple_baseline,simple_entropy_bits,excess_entropy_bits";
    }
    const auto id = report_adjustment ? clab::temporal_categorical_context_adjustment_id
                  : state_threshold ? clab::temporal_categorical_context_states_id
                  : horizon ? clab::temporal_categorical_context_horizon_id : clab::temporal_categorical_context_id;
    write_temporal_prefix(out, trace.metadata(), window, result, id, columns);
    if (horizon) {
        out << ',' << *horizon;
    }
    out << ',' << split.site << ',' << alphabet_size << ',' << maximum_depth;
    if (const auto& costs = result.costs) {
        out << ',' << costs->scored_symbols << ',' << costs->fitted_period
            << ',' << costs->iid_bits << ',' << costs->persistence_bits << ',' << costs->periodic_bits
            << ',' << costs->context_bits << ',' << costs->gain_bits_per_symbol() << ',';
        for (std::size_t i = 0; i < costs->context_depth_counts.size(); ++i) {
            if (i) {
                out << ' ';
            }
            out << costs->context_depth_counts[i];
        }
    } else {
        out << ",,,,,,,,";
    }
    if (state_threshold) {
        out << ',' << *state_threshold;
        if (result.costs && result.costs->states) {
            const auto& costs = *result.costs;
            const auto& states = *costs.states;
            out << ',' << states.supported_contexts << ',' << states.target_counts.size()
                << ',' << costs.scored_symbols - states.unknown_targets << ',' << states.unknown_targets
                << ',' << static_cast<double>(states.unknown_targets) / static_cast<double>(costs.scored_symbols)
                << ',';
            if (states.known_entropy_bits) {
                out << *states.known_entropy_bits;
            }
            out << ',';
            for (std::size_t i = 0; i < states.target_counts.size(); ++i) {
                if (i) {
                    out << ' ';
                }
                out << states.target_counts[i];
            }
        } else {
            out << ",,,,,,,";
        }
    }
    if (report_adjustment) {
        out << ',';
        if (result.costs && result.costs->states) {
            out << result.costs->states->simple_baseline;
        }
        out << ',';
        if (result.costs && result.costs->states && result.costs->states->simple_entropy_bits) {
            out << *result.costs->states->simple_entropy_bits;
        }
        out << ',';
        if (result.costs && result.costs->states && result.costs->states->excess_entropy_bits) {
            out << *result.costs->states->excess_entropy_bits;
        }
    }
    out << ',' << status_name(result.status) << ',' << result.reason << '\n';
    checked_flush(out);
}

struct PermutationOptions {
    std::size_t count;
    std::uint64_t seed;
    bool shared_sites;
    std::optional<clab::CategoricalMotifAnchor> anchor;
};

void append_permutation_columns(std::string& columns, std::string_view absence_column) {
    columns += ",permutation_id,seed,draws_requested,draws_complete,";
    columns += absence_column;
    columns += ",draws_budget_exceeded,statistic_bits,extreme_draws,p_numerator,p_denominator,draw_gains_bits";
}

template <typename Result, typename Gain>
void write_permutation_costs(std::ostream& out, const Result& result, PermutationOptions options,
                             std::string_view id, Gain charged_gain) {
    std::size_t complete = 0, absent = 0;
    for (const auto& draw : result.draws) {
        if (draw.status == clab::MetricStatus::valid) {
            ++complete;
            absent += !draw.charged_gain_bits;
        }
    }
    out << ',' << id << ',' << options.seed << ',' << options.count
        << ',' << complete << ',' << absent << ',' << result.draws.size() - complete << ',';
    if (result.observed.costs) {
        out << std::max<std::int64_t>(0, ((*result.observed.costs).*charged_gain)().value_or(0));
    }
    if (result.at_least_observed) {
        out << ',' << *result.at_least_observed << ',' << *result.at_least_observed + 1 << ',' << options.count + 1;
    } else {
        out << ",,,";
    }
    out << ',';
    for (std::size_t i = 0; i < result.draws.size(); ++i) {
        if (i) {
            out << ' ';
        }
        const auto& draw = result.draws[i];
        if (draw.charged_gain_bits) {
            out << *draw.charged_gain_bits;
        } else {
            out << (draw.status == clab::MetricStatus::valid ? "absent" : status_name(draw.status));
        }
    }
}

void write_motif_evidence(std::ostream& out, const clab::TemporalMotifEvidence& observed) {
    out << ',';
    for (std::size_t i = 0; i < observed.pattern.size(); ++i) {
        if (i) {
            out << ' ';
        }
        out << observed.pattern[i];
    }
    out << ',';
    const char* separator = "";
    for (std::size_t frame = 0; frame < observed.test_placements.size(); ++frame) {
        for (const auto site : observed.test_placements[frame]) {
            out << separator << frame << ':' << site;
            separator = " ";
        }
    }
}

void report_dictionary_temporal(clab::TraceReader& trace, std::ostream& out, clab::TemporalCategoricalSplit split,
                                std::optional<PermutationOptions> options, bool evidence) {
    const auto evaluation = [&] {
        if (options && options->anchor) {
            return clab::score_categorical_motif_dictionary_anchored_permutations(
                trace, split, *options->anchor, options->count, options->seed);
        }
        if (options) {
            return clab::score_categorical_motif_dictionary_site_permutations(trace, split, options->count, options->seed);
        }
        return clab::TemporalDictionaryPermutationResult{
            evidence ? clab::score_categorical_motif_dictionary_evidence(trace, split)
                     : clab::score_categorical_motif_dictionary_temporal(trace, split), {}, {}};
    }();
    const auto& result = evaluation.observed;
    std::string columns(dictionary_cost_columns);
    if (options) {
        if (options->anchor) {
            columns += ",anchor_start,anchor_width";
        }
        append_permutation_columns(columns, "draws_no_training_dictionary");
    }
    if (evidence) {
        columns += ",first_pattern,first_test_placements,second_pattern,second_test_placements";
    }
    write_temporal_prefix(out, trace.metadata(), split, result, clab::categorical_frozen_dictionary_code_id, columns);
    out << ',' << clab::categorical_frozen_code_id << ',';
    if (const auto& costs = result.costs) {
        const ModelAndTestBits baseline{costs->baseline_model.length.total_bits(), costs->baseline_test_bits};
        if (const auto& pair = costs->dictionary) {
            write_dictionary_costs(out, pair->test, pair->model.length.total_bits(), pair->placement_bits,
                                   pair->occurrences, {pair->first_model.length.total_bits(), pair->first_test_bits},
                                   baseline);
        } else {
            write_dictionary_baseline_only(out, baseline);
        }
    } else {
        out << ",,,,,,,,,,,,,,";
    }
    if (options) {
        if (const auto& anchor = options->anchor) {
            out << ',' << anchor->start << ',' << anchor->width;
        }
        const auto id = options->anchor ? clab::temporal_dictionary_anchored_permutation_id
                                        : clab::temporal_dictionary_site_permutation_id;
        write_permutation_costs(out, evaluation, *options, id,
                                &clab::TemporalCategoricalDictionaryCosts::charged_gain_vs_first_bits);
    }
    if (evidence) {
        if (result.costs && result.costs->dictionary) {
            for (const auto& entry : *result.costs->dictionary->evidence) {
                write_motif_evidence(out, entry);
            }
        } else {
            out << ",,,,";
        }
    }
    out << ',' << status_name(result.status) << ',' << result.reason << '\n';
    checked_flush(out);
}

void report_motif_temporal(clab::TraceReader& trace, std::ostream& out, clab::TemporalCategoricalSplit split,
                           std::optional<PermutationOptions> options, bool evidence) {
    const auto score = evidence ? clab::score_categorical_motif_site_evidence
                     : options && options->shared_sites ? clab::score_categorical_motif_site_permutations
                     : clab::score_categorical_motif_permutations;
    const auto evaluation = options
        ? score(trace, split, options->count, options->seed, {})
        : clab::TemporalMotifPermutationResult{clab::score_categorical_motif_temporal(trace, split), {}, {}};
    const auto& result = evaluation.observed;
    std::string columns = "baseline_id,model_bits,test_header_bits,placement_bits,residual_bits,test_bits,"
                          "occurrences,baseline_model_bits,baseline_test_bits,conditional_gain_bits,charged_gain_bits";
    if (options) {
        append_permutation_columns(columns, "draws_no_training_motif");
    }
    if (evidence) {
        columns += ",motif_pattern,test_placements";
    }
    write_temporal_prefix(out, trace.metadata(), split, result, clab::categorical_frozen_motif_code_id, columns);
    out << ',' << clab::categorical_frozen_code_id;
    if (const auto& costs = result.costs) {
        const auto baseline_model = costs->baseline_model.length.total_bits();
        if (const auto& motif = costs->motif) {
            const auto model = motif->model.length.total_bits();
            const auto test = motif->test_bits();
            const auto gain = static_cast<std::int64_t>(costs->baseline_test_bits) - static_cast<std::int64_t>(test);
            out << ',' << model << ',' << motif->test_header_bits << ',' << motif->placement_bits
                << ',' << motif->residual_bits << ',' << test << ',' << motif->occurrences
                << ',' << baseline_model << ',' << costs->baseline_test_bits << ',' << gain
                << ',' << *costs->charged_gain_bits();
        } else {
            out << ",,,,,,," << baseline_model << ',' << costs->baseline_test_bits << ",,";
        }
    } else {
        out << ",,,,,,,,,,";
    }
    if (options) {
        const auto id = options->shared_sites ? clab::temporal_motif_site_permutation_id
                                              : clab::temporal_motif_permutation_id;
        write_permutation_costs(out, evaluation, *options, id, &clab::TemporalCategoricalMotifCosts::charged_gain_bits);
    }
    if (evidence) {
        if (result.costs && result.costs->motif) {
            write_motif_evidence(out, *result.costs->motif->evidence);
        } else {
            out << ",,";
        }
    }
    out << ',' << status_name(result.status) << ',' << result.reason << '\n';
    checked_flush(out);
}

}

int main(int argc, char** argv) {
    try {
        auto& out = std::cout;
        const auto mode = argc > 1 ? std::string_view(argv[1]) : std::string_view{};
        const bool context_adjustment = mode == "--categorical-context-adjustment";
        const bool context_states = context_adjustment || mode == "--categorical-context-states";
        const bool context_horizon = context_states || mode == "--categorical-context-horizon";
        if (mode == "--categorical-context" || context_horizon) {
            if (argc != (context_states ? 11 : context_horizon ? 10 : 9)) {
                return usage();
            }
            const auto train = parse_unsigned(argv[2]), guard = parse_unsigned(argv[3]);
            const auto test = parse_unsigned(argv[4]), site = parse_unsigned(argv[5]);
            const auto alphabet = parse_unsigned(argv[6]), depth = parse_unsigned(argv[7]);
            if (!train.value_or(0) || !guard.value_or(0) || !test.value_or(0) || !site ||
                !alphabet.value_or(0) || *alphabet > clab::categorical_context_max_alphabet ||
                !depth || *depth > clab::categorical_context_max_depth) {
                std::cerr << "clab-eval: invalid categorical context window, site, alphabet size, or depth\n";
                return 2;
            }
            std::optional<std::size_t> horizon;
            if (context_horizon) {
                horizon = parse_unsigned(argv[8]);
                if (!horizon || !clab::supported_categorical_context_horizon(*horizon)) {
                    std::cerr << "clab-eval: categorical context horizon must be 1 or 4\n";
                    return 2;
                }
            }
            std::optional<std::size_t> state_threshold;
            if (context_states) {
                state_threshold = parse_unsigned(argv[9]);
                if (!state_threshold || *state_threshold > clab::categorical_context_max_js_millibits) {
                    std::cerr << "clab-eval: context JS threshold must be an integer from 0 to 1000 millibits\n";
                    return 2;
                }
            }
            clab::TraceReader trace(argv[argc - 1]);
            report_context(trace, out, {*train, *guard, *test, *site}, *alphabet, *depth, horizon,
                           state_threshold, context_adjustment);
            return 0;
        }
        if (mode == "--categorical-motif" || mode == "--categorical-motif-dictionary") {
            if (argc != 3) {
                return usage();
            }
            clab::TraceReader trace(argv[2]);
            if (mode == "--categorical-motif-dictionary") {
                report_categorical_motif_dictionary(trace, out);
            } else {
                report_categorical_motifs(trace, out);
            }
            return 0;
        }
        const bool anchored = mode == "--categorical-motif-dictionary-anchored-permutation";
        const bool dictionary_permutation = mode == "--categorical-motif-dictionary-site-permutation" || anchored;
        const bool motif_evidence = mode == "--categorical-motif-site-evidence";
        const bool dictionary_evidence = mode == "--categorical-motif-dictionary-temporal-evidence";
        const bool shared_site_permutation = mode == "--categorical-motif-site-permutation" ||
                                             motif_evidence || dictionary_permutation;
        const bool permutation = shared_site_permutation || mode == "--categorical-motif-permutation";
        const bool dictionary_temporal = mode == "--categorical-motif-dictionary-temporal" ||
                                         dictionary_permutation || dictionary_evidence;
        if (mode == "--categorical-temporal" || mode == "--categorical-motif-temporal" ||
            dictionary_temporal || permutation) {
            const int draw_arg = anchored ? 8 : 6;
            if (argc != (permutation ? draw_arg + 3 : 7)) {
                return usage();
            }
            const auto train = parse_unsigned(argv[2]), guard = parse_unsigned(argv[3]);
            const auto test = parse_unsigned(argv[4]), sites = parse_unsigned(argv[5]);
            if (!train.value_or(0) || !guard.value_or(0) || !test.value_or(0) || !sites.value_or(0)) {
                std::cerr << "clab-eval: categorical temporal sizes must be positive integers\n";
                return 2;
            }
            std::optional<PermutationOptions> options;
            if (permutation) {
                const auto draws = parse_unsigned(argv[draw_arg]);
                const auto seed = parse_unsigned<std::uint64_t>(argv[draw_arg + 1]);
                if (!draws.value_or(0) || *draws > clab::temporal_motif_permutation_limit || !seed) {
                    std::cerr << "clab-eval: invalid permutation draw count or seed\n";
                    return 2;
                }
                options = PermutationOptions{*draws, *seed, shared_site_permutation, std::nullopt};
                if (anchored) {
                    const auto start = parse_unsigned(argv[6]), width = parse_unsigned(argv[7]);
                    if (!start || !width) {
                        std::cerr << "clab-eval: invalid motif anchor start or width\n";
                        return 2;
                    }
                    options->anchor = clab::CategoricalMotifAnchor{*start, *width};
                }
            }
            clab::TraceReader trace(argv[permutation ? draw_arg + 2 : 6]);
            const clab::TemporalCategoricalSplit split{*train, *guard, *test, *sites};
            if (dictionary_temporal) {
                report_dictionary_temporal(trace, out, split, options, dictionary_evidence);
            } else if (mode != "--categorical-temporal") {
                report_motif_temporal(trace, out, split, options, motif_evidence);
            } else {
                report_temporal(trace, out, split);
            }
            return 0;
        }
        if (mode == "--categorical-heldout" || mode == "--categorical-motif-heldout" ||
            mode == "--categorical-motif-dictionary-heldout") {
            if (argc != 6) {
                return usage();
            }
            const auto train = parse_unsigned(argv[2]), guard = parse_unsigned(argv[3]), test = parse_unsigned(argv[4]);
            if (!train || !guard || !test || *train == 0 || *test == 0 ||
                *guard > std::numeric_limits<std::size_t>::max() - *train ||
                *test > std::numeric_limits<std::size_t>::max() - (*train + *guard)) {
                std::cerr << "clab-eval: invalid categorical region sizes\n";
                return 2;
            }
            clab::TraceReader trace(argv[5]);
            const auto model = mode == "--categorical-motif-dictionary-heldout" ? HeldOutModel::dictionary
                             : mode == "--categorical-motif-heldout" ? HeldOutModel::motif : HeldOutModel::huffman;
            report_heldout(trace, out, {*train, *guard, *test}, model);
            return 0;
        }
        if (mode == "--categorical-baselines" || mode == "--categorical-iid" ||
            mode == "--categorical-compare") {
            if (argc != 3) {
                return usage();
            }
            clab::TraceReader trace(argv[2]);
            auto report = CategoricalReport::baselines;
            if (mode == "--categorical-iid") {
                report = CategoricalReport::iid;
            } else if (mode == "--categorical-compare") {
                report = CategoricalReport::comparison;
            }
            report_categorical_baselines(trace, out, report);
            return 0;
        }
        if (argc == 2 && std::string_view(argv[1]) == "--list-metrics") {
            out << "metric_id,channel,unit\n";
            for (const auto& metric : clab::metric_catalog()) {
                out << metric.id << ',' << metric.channel << ',' << metric.unit << '\n';
            }
            checked_flush(out);
            return 0;
        }
        std::vector<std::string_view> selected;
        std::optional<clab::HistogramCache> cache;
        const bool print_plan = argc > 1 && std::string_view(argv[1]) == "--plan-metrics";
        int arg = print_plan ? 2 : 1;
        while (arg < argc) {
            const std::string_view flag = argv[arg];
            if (flag == "--metric") {
                if (arg + (print_plan ? 1 : 2) >= argc) {
                    return usage();
                }
                const std::string_view id = argv[arg + 1];
                if (!clab::find_metric(id)) {
                    std::cerr << "clab-eval: unknown metric ID: " << id << '\n';
                    return 2;
                }
                selected.push_back(id);
            } else if (flag == "--cache-dir") {
                if (print_plan || cache || arg + 2 >= argc || !argv[arg + 1][0]) {
                    return usage();
                }
                cache.emplace(argv[arg + 1]);
            } else {
                break;
            }
            arg += 2;
        }
        if (print_plan) {
            if (arg != argc) {
                return usage();
            }
            out << "kind,id\n";
            for (const auto& id : clab::plan_metrics(selected)) {
                out << (clab::find_metric(id) ? "metric" : "artifact") << ',' << id << '\n';
            }
            checked_flush(out);
            return 0;
        }
        if (arg != argc - 1) {
            return usage();
        }
        clab::TraceReader trace(argv[arg]);
        out.imbue(std::locale::classic());
        out << std::setprecision(std::numeric_limits<double>::max_digits10);
        out << "run_id,sequence,work,simulated_time,time_unit,encoding,exact,metric_id,symbol,value,status\n";
        const auto write_row = [&](const clab::MetricRow& row) {
            const auto& meta = trace.metadata();
            csv_text(out, meta.run_id);
            out << ',';
            if (row.stamp) {
                out << row.stamp->sequence << ',' << row.stamp->work << ',' << row.stamp->simulated_time;
            } else {
                out << ",,";
            }
            out << ',';
            csv_text(out, meta.time_unit);
            out << ',';
            csv_text(out, meta.encoding);
            out << ',' << (meta.exact ? "true" : "false") << ',' << row.id << ',';
            if (row.symbol) {
                out << *row.symbol;
            }
            out << ',';
            if (row.value) {
                std::visit([&](auto value) { out << value; }, *row.value);
            }
            out << ',' << status_name(row.status) << '\n';
        };
        if (cache) {
            clab::evaluate(trace, write_row, {}, selected, *cache);
        } else {
            clab::evaluate(trace, write_row, {}, selected);
        }
        checked_flush(out);
        if (cache) {
            const auto stats = cache->stats();
            std::cerr << "symbol_histogram_cache hits=" << stats.hits << " misses=" << stats.misses
                      << " stores=" << stats.stores << " skipped=" << stats.skipped
                      << " write_failures=" << stats.write_failures << '\n';
        }
    } catch (const std::exception& error) {
        std::cerr << "clab-eval: " << error.what() << '\n';
        return 1;
    }
}
