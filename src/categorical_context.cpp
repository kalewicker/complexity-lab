#include <clab/categorical_context.hpp>

#include <algorithm>
#include <cmath>
#include <map>

namespace clab {
namespace {
constexpr std::size_t max_period = 8;
constexpr std::size_t minimum_context_support = 32;
using Context = std::vector<TypeId>;

struct Frequencies {
    std::array<std::size_t, categorical_context_max_alphabet> symbols{};
    std::size_t total{};

    void add(TypeId label) {
        ++symbols[label];
        ++total;
    }

    double bits(TypeId label, std::size_t alphabet) const {
        return -std::log2((static_cast<double>(symbols[label]) + 0.5) /
                          (static_cast<double>(total) + 0.5 * static_cast<double>(alphabet)));
    }
};

struct LagPredictor {
    std::size_t lag;
    double match_bits, mismatch_bits, training_bits;

    double bits(std::span<const TypeId> input, std::size_t i) const {
        return input[i] == input[i - lag] ? match_bits : mismatch_bits;
    }
};

LagPredictor fit_lag(std::span<const TypeId> training, std::size_t lag, std::size_t alphabet,
                     std::size_t first_target = max_period) {
    if (alphabet == 1) {
        return {lag, 0, 0, 0};
    }
    const auto trials = training.size() - first_target;
    std::size_t matches = 0;
    for (std::size_t i = first_target; i < training.size(); ++i) {
        matches += training[i] == training[i - lag];
    }
    const auto denominator = static_cast<double>(trials) + 1.0;
    const auto match = (static_cast<double>(matches) + 0.5) / denominator;
    const auto mismatch = (static_cast<double>(trials - matches) + 0.5) / denominator;
    const auto match_bits = -std::log2(match);
    const auto mismatch_bits = -std::log2(mismatch / static_cast<double>(alphabet - 1));
    return {lag, match_bits, mismatch_bits,
            static_cast<double>(matches) * match_bits + static_cast<double>(trials - matches) * mismatch_bits};
}

double lag_loss(const LagPredictor& model, std::span<const TypeId> input, std::size_t first_target) {
    double bits = 0;
    for (std::size_t i = first_target; i < input.size(); ++i) {
        bits += model.bits(input, i);
    }
    return bits;
}
}

double CategoricalContextCosts::gain_bits_per_symbol() const noexcept {
    return (std::min({iid_bits, persistence_bits, periodic_bits}) - context_bits) /
           static_cast<double>(scored_symbols);
}

CategoricalContextResult score_categorical_context(std::span<const TypeId> training,
                                                   std::span<const TypeId> test,
                                                   std::size_t alphabet_size, std::size_t maximum_depth) {
    return score_categorical_context(training, test, alphabet_size, maximum_depth, 1);
}

CategoricalContextResult score_categorical_context(std::span<const TypeId> training,
                                                   std::span<const TypeId> test,
                                                   std::size_t alphabet_size, std::size_t maximum_depth,
                                                   std::size_t horizon) {
    if (!alphabet_size || alphabet_size > categorical_context_max_alphabet ||
        maximum_depth > categorical_context_max_depth) {
        throw Error(ErrorCode::invalid, "invalid categorical context alphabet size or depth");
    }
    if (!supported_categorical_context_horizon(horizon)) {
        throw Error(ErrorCode::invalid, "categorical context horizon must be 1 or 4");
    }
    const auto gap = horizon - 1;
    const auto first_target = max_period + gap;
    if (training.size() > categorical_context_symbol_limit || test.size() > categorical_context_symbol_limit) {
        return {MetricStatus::budget_exceeded, "context_symbol_limit", std::nullopt};
    }
    const auto outside_alphabet = [alphabet_size](TypeId label) { return label >= alphabet_size; };
    if (std::ranges::any_of(training, outside_alphabet) || std::ranges::any_of(test, outside_alphabet)) {
        return {MetricStatus::unsupported, "label_outside_alphabet", std::nullopt};
    }
    if (training.size() <= first_target || test.size() <= first_target) {
        return {MetricStatus::insufficient_data, "too_few_context_symbols", std::nullopt};
    }

    Frequencies iid;
    std::map<Context, Frequencies> contexts;
    for (std::size_t i = 0; i < training.size(); ++i) {
        iid.add(training[i]);
        const auto available = i - std::min(i, gap);
        for (std::size_t depth = 1; depth <= std::min(maximum_depth, available); ++depth) {
            const auto history = training.subspan(available - depth, depth);
            contexts[Context(history.begin(), history.end())].add(training[i]);
        }
    }
    const auto persistence = fit_lag(training, horizon, alphabet_size, first_target);
    auto periodic = fit_lag(training, 2, alphabet_size);
    for (std::size_t lag = 3; lag <= max_period; ++lag) {
        const auto candidate = fit_lag(training, lag, alphabet_size);
        if (candidate.training_bits < periodic.training_bits) {
            periodic = candidate;
        }
    }
    CategoricalContextCosts costs{};
    costs.scored_symbols = test.size() - first_target;
    costs.fitted_period = periodic.lag;
    costs.persistence_bits = lag_loss(persistence, test, first_target);
    // Step back whole periods until the target phase falls within the observed history.
    const auto phase_lag = ((horizon + periodic.lag - 1) / periodic.lag) * periodic.lag;
    costs.periodic_bits = lag_loss(fit_lag(training, phase_lag, alphabet_size, first_target), test, first_target);
    for (std::size_t i = first_target; i < test.size(); ++i) {
        const auto label = test[i];
        costs.iid_bits += iid.bits(label, alphabet_size);
        const Frequencies* chosen = &iid;
        auto depth = maximum_depth;
        for (; depth != 0; --depth) {
            const auto history = test.subspan(i - gap - depth, depth);
            const auto match = contexts.find(Context(history.begin(), history.end()));
            if (match != contexts.end() && match->second.total >= minimum_context_support) {
                chosen = &match->second;
                break;
            }
        }
        costs.context_bits += chosen->bits(label, alphabet_size);
        ++costs.context_depth_counts[depth];
    }
    return {MetricStatus::valid, "", costs};
}

}
