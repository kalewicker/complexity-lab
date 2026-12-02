#include <clab/categorical_context.hpp>

#include <algorithm>
#include <cmath>
#include <map>
#include <tuple>

namespace clab {
namespace {
constexpr std::size_t max_period = 8;
constexpr std::size_t minimum_context_support = 32;
using Context = std::vector<TypeId>;

struct Frequencies {
    std::array<std::size_t, categorical_context_max_alphabet> symbols{};
    std::size_t total{};
    std::size_t first_target{};
    std::optional<std::size_t> state;

    void add(TypeId label) {
        ++symbols[label];
        ++total;
    }

    double probability(TypeId label, std::size_t alphabet) const {
        return (static_cast<double>(symbols[label]) + 0.5) /
               (static_cast<double>(total) + 0.5 * static_cast<double>(alphabet));
    }

    double bits(TypeId label, std::size_t alphabet) const {
        return -std::log2(probability(label, alphabet));
    }
};

double js_bits(const Frequencies& a, const Frequencies& b, std::span<const TypeId> labels) {
    double distance = 0;
    for (const auto label : labels) {
        const auto p = a.probability(label, labels.size());
        const auto q = b.probability(label, labels.size());
        const auto midpoint = (p + q) / 2;
        distance += (p * std::log2(p / midpoint) + q * std::log2(q / midpoint)) / 2;
    }
    return std::max(0.0, distance);
}

CategoricalContextStates cluster_contexts(std::map<Context, Frequencies>& contexts,
                                          std::span<const TypeId> training, std::size_t alphabet,
                                          std::size_t threshold_millibits) {
    std::vector<TypeId> labels;
    std::array<bool, categorical_context_max_alphabet> seen{};
    // Sum JS terms in first-appearance order to keep observed label renaming
    // from changing floating-point summation order near the threshold.
    for (const auto label : training) {
        if (!seen[label]) {
            labels.push_back(label);
            seen[label] = true;
        }
    }
    for (TypeId label = 0; label < alphabet; ++label) {
        if (!seen[label]) {
            labels.push_back(label);
        }
    }
    std::vector<std::pair<std::size_t, Frequencies*>> eligible;
    for (auto& [context, counts] : contexts) {
        if (counts.total >= minimum_context_support) {
            eligible.emplace_back(context.size(), &counts);
        }
    }
    std::ranges::sort(eligible, {}, [](const auto& item) {
        return std::tuple{item.second->first_target, item.first};
    });

    const auto radius = static_cast<double>(threshold_millibits) / 1000.0;
    std::vector<const Frequencies*> representatives;
    for (const auto& [depth, counts] : eligible) {
        const auto matches = std::ranges::find_if(representatives, [&](const auto* representative) {
            if (threshold_millibits == 0) {
                return std::ranges::all_of(labels, [&](const auto label) {
                    return (2 * counts->symbols[label] + 1) * (2 * representative->total + alphabet) ==
                           (2 * representative->symbols[label] + 1) * (2 * counts->total + alphabet);
                });
            }
            return js_bits(*counts, *representative, labels) <= radius;
        });
        counts->state = static_cast<std::size_t>(matches - representatives.begin());
        if (matches == representatives.end()) {
            representatives.push_back(counts);
        }
    }
    CategoricalContextStates states;
    states.supported_contexts = eligible.size();
    states.target_counts.resize(representatives.size());
    return states;
}

struct LagPredictor {
    std::size_t lag;
    double match_bits, mismatch_bits, training_bits;
    double match_probability, other_probability;
    bool uniform;

    double bits(std::span<const TypeId> input, std::size_t i) const {
        return input[i] == input[i - lag] ? match_bits : mismatch_bits;
    }

    bool has_distinct_states(double radius) const {
        if (uniform) {
            return false;
        }
        if (radius == 0) {
            return true;
        }
        // Changing the reference label swaps exactly two probabilities.
        const auto midpoint = (match_probability + other_probability) / 2;
        const auto divergence = match_probability * std::log2(match_probability / midpoint) +
                                other_probability * std::log2(other_probability / midpoint);
        return divergence > radius;
    }
};

LagPredictor fit_lag(std::span<const TypeId> training, std::size_t lag, std::size_t alphabet,
                     std::size_t first_target = max_period) {
    if (alphabet == 1) {
        return {lag, 0, 0, 0, 1, 0, true};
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
    const auto other_probability = mismatch / static_cast<double>(alphabet - 1);
    const auto mismatch_bits = -std::log2(other_probability);
    return {lag, match_bits, mismatch_bits,
            static_cast<double>(matches) * match_bits + static_cast<double>(trials - matches) * mismatch_bits,
            match, other_probability, alphabet * (2 * matches + 1) == 2 * (trials + 1)};
}

double lag_loss(const LagPredictor& model, std::span<const TypeId> input, std::size_t first_target) {
    double bits = 0;
    for (std::size_t i = first_target; i < input.size(); ++i) {
        bits += model.bits(input, i);
    }
    return bits;
}

double occupancy_entropy(std::span<const std::size_t> counts, std::size_t known) {
    double entropy = 0;
    for (const auto count : counts) {
        if (count) {
            const auto fraction = static_cast<double>(count) / static_cast<double>(known);
            entropy -= fraction * std::log2(fraction);
        }
    }
    return entropy;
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
    return score_categorical_context(training, test, alphabet_size, maximum_depth, horizon, std::nullopt);
}

CategoricalContextResult score_categorical_context(std::span<const TypeId> training,
                                                   std::span<const TypeId> test,
                                                   std::size_t alphabet_size, std::size_t maximum_depth,
                                                   std::size_t horizon,
                                                   std::optional<std::size_t> state_js_millibits) {
    if (!alphabet_size || alphabet_size > categorical_context_max_alphabet ||
        maximum_depth > categorical_context_max_depth) {
        throw Error(ErrorCode::invalid, "invalid categorical context alphabet size or depth");
    }
    if (!supported_categorical_context_horizon(horizon)) {
        throw Error(ErrorCode::invalid, "categorical context horizon must be 1 or 4");
    }
    if (state_js_millibits.value_or(0) > categorical_context_max_js_millibits) {
        throw Error(ErrorCode::invalid, "categorical context JS threshold must be at most 1000 millibits");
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
            auto [entry, first] = contexts.try_emplace(Context(history.begin(), history.end()));
            if (first) {
                entry->second.first_target = i;
            }
            entry->second.add(training[i]);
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
    if (state_js_millibits) {
        costs.states = cluster_contexts(contexts, training, alphabet_size, *state_js_millibits);
    }
    costs.scored_symbols = test.size() - first_target;
    costs.fitted_period = periodic.lag;
    costs.persistence_bits = lag_loss(persistence, test, first_target);
    // Step back whole periods until the target phase falls within the observed history.
    const auto phase_lag = ((horizon + periodic.lag - 1) / periodic.lag) * periodic.lag;
    const auto phase_model = fit_lag(training, phase_lag, alphabet_size, first_target);
    costs.periodic_bits = lag_loss(phase_model, test, first_target);
    std::array<std::size_t, categorical_context_max_alphabet> persistence_counts{}, periodic_counts{};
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
        if (costs.states) {
            if (chosen->state) {
                ++costs.states->target_counts[*chosen->state];
                ++persistence_counts[test[i - persistence.lag]];
                ++periodic_counts[test[i - phase_model.lag]];
            } else {
                ++costs.states->unknown_targets;
            }
        }
    }
    if (costs.states) {
        auto& states = *costs.states;
        const auto best = std::min({costs.iid_bits, costs.persistence_bits, costs.periodic_bits});
        const LagPredictor* lag = nullptr;
        std::span<std::size_t> counts;
        if (best == costs.iid_bits) {
            states.simple_baseline = "iid";
        } else if (best == costs.persistence_bits) {
            states.simple_baseline = "persistence";
            lag = &persistence;
            counts = persistence_counts;
        } else {
            states.simple_baseline = "periodic";
            lag = &phase_model;
            counts = periodic_counts;
        }
        const auto known = costs.scored_symbols - states.unknown_targets;
        if (known) {
            const auto radius = static_cast<double>(*state_js_millibits) / 1000;
            states.known_entropy_bits = occupancy_entropy(states.target_counts, known);
            states.simple_entropy_bits = 0;
            if (lag && lag->has_distinct_states(radius)) {
                std::ranges::sort(counts);
                states.simple_entropy_bits = occupancy_entropy(counts, known);
            }
            states.excess_entropy_bits = std::max(0.0, *states.known_entropy_bits - *states.simple_entropy_bits);
        }
    }
    return {MetricStatus::valid, "", costs};
}

}
