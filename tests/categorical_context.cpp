#include <clab/categorical_context.hpp>

#include <cmath>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <sstream>
#include <stdexcept>

namespace {
void require(bool ok, const char* description) {
    if (!ok) {
        throw std::runtime_error(description);
    }
}

clab::CategoricalContextCosts valid(const clab::CategoricalContextResult& result) {
    require(result.status == clab::MetricStatus::valid && result.costs && result.reason.empty(),
            "expected valid categorical context scores");
    return *result.costs;
}

void check_support_and_missing() {
    using clab::score_categorical_context;
    std::vector<clab::TypeId> train(40, 0);
    const std::array<clab::TypeId, 10> test{0, 0, 0, 0, 0, 0, 0, 0, 1, 0};
    const auto costs = valid(score_categorical_context(train, test, 3, 1));
    require(costs.scored_symbols == 2 && costs.context_depth_counts[0] == 1 &&
            costs.context_depth_counts[1] == 1, "context backoff on a training-unseen label");
    const auto backoff_loss = std::log2(83.0 / 81.0);
    require(std::abs(costs.iid_bits - (std::log2(83.0) + backoff_loss)) < 1e-12 &&
            std::abs(costs.context_bits - (std::log2(81.0) + backoff_loss)) < 1e-12,
            "hand-computed frozen Jeffreys predictions");
    auto changed = test;
    changed.back() = 2;
    const auto prefix = valid(score_categorical_context(train, std::span(test).first(9), 3, 1));
    const auto changed_costs = valid(score_categorical_context(train, changed, 3, 1));
    require(std::abs(prefix.context_bits - std::log2(81.0)) < 1e-12 &&
            std::abs(changed_costs.context_bits - (prefix.context_bits + std::log2(83.0))) < 1e-12,
            "held-out targets do not update or leak into the model");
    train.resize(32);
    require(valid(score_categorical_context(train, test, 3, 1)).context_depth_counts[0] == 2,
            "31 context occurrences fall back");
    train.resize(33);
    require(valid(score_categorical_context(train, test, 3, 1)).context_depth_counts[1] == 1,
            "32 context occurrences are eligible");
    const auto short_result = score_categorical_context(std::span(train).first(8), test, 3, 1);
    const auto short_test = score_categorical_context(train, std::span(test).first(8), 3, 1);
    const auto unsupported = score_categorical_context(train, test, 1, 1);
    const auto budget = score_categorical_context(train, std::vector<clab::TypeId>(4097), 3, 1);
    require(short_result.status == clab::MetricStatus::insufficient_data && !short_result.costs &&
            short_test.status == clab::MetricStatus::insufficient_data && !short_test.costs &&
            unsupported.status == clab::MetricStatus::unsupported && !unsupported.costs &&
            budget.status == clab::MetricStatus::budget_exceeded && !budget.costs,
            "missing predictor inputs must leave costs absent");
    const auto singleton = valid(score_categorical_context(train, train, 1, 8));
    require(singleton.iid_bits == 0 && singleton.context_bits == 0 && singleton.periodic_bits == 0 &&
            singleton.persistence_bits == 0, "single-label observations are exactly predictable");
}
}

void categorical_context_fixtures() {
    check_support_and_missing();
    constexpr std::size_t train_size = 1024, test_size = 512;
    std::array<std::vector<clab::TypeId>, 3> series;
    for (auto& values : series) {
        values.resize(train_size + test_size);
    }
    auto& [iid, periodic, xor_plant] = series;
    clab::Rng iid_random(19), plant_random(19);
    const std::array<clab::TypeId, 7> word{0, 0, 0, 1, 0, 1, 1};
    xor_plant[1] = 1;
    for (std::size_t i = 0; i < iid.size(); ++i) {
        iid[i] = static_cast<clab::TypeId>(iid_random.next() & 1u);
        periodic[i] = word[i % word.size()];
        if (i > 1) {
            xor_plant[i] = xor_plant[i-1] ^ xor_plant[i-2] ^ ((plant_random.next() & 7u) == 0);
        }
    }
    const std::array names{"iid", "periodic", "xor"};
    std::ostringstream report;
    report << std::setprecision(12);
    for (std::size_t i = 0; i < series.size(); ++i) {
        const auto symbols = std::span(series[i]);
        const auto train = symbols.first(train_size);
        const auto test = symbols.last(test_size);
        const auto costs = valid(clab::score_categorical_context(train, test, 2, 2));
        const auto ablated = valid(clab::score_categorical_context(train, test, 2, 0));
        require(costs.scored_symbols == 504 &&
                std::accumulate(costs.context_depth_counts.begin(), costs.context_depth_counts.end(),
                                std::size_t{0}) == costs.scored_symbols &&
                ablated.context_bits == costs.iid_bits && ablated.scored_symbols == costs.scored_symbols,
                "context predictors and depth-zero ablation use the same targets");
        if (i == 1) {
            require(costs.fitted_period == 7, "training selects the planted period");
        }
        auto renamed = series[i];
        for (auto& label : renamed) {
            label ^= 1u;
        }
        const auto mapped = valid(clab::score_categorical_context(
            std::span(renamed).first(train_size), std::span(renamed).last(test_size), 2, 2));
        require(mapped.context_bits == costs.context_bits && mapped.iid_bits == costs.iid_bits &&
                mapped.periodic_bits == costs.periodic_bits && mapped.persistence_bits == costs.persistence_bits &&
                mapped.fitted_period == costs.fitted_period &&
                mapped.context_depth_counts == costs.context_depth_counts, "categorical context relabeling");
        report << "T09," << names[i] << ',' << costs.scored_symbols << ',' << costs.fitted_period << ','
               << costs.iid_bits << ',' << costs.persistence_bits << ',' << costs.periodic_bits << ','
               << costs.context_bits << ',' << costs.gain_bits_per_symbol() << '\n';
    }
    std::cout << report.str();
}
