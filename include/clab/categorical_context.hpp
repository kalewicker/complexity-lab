#pragma once

#include <clab/evaluator.hpp>

namespace clab {

inline constexpr std::size_t categorical_context_symbol_limit = 4096;
inline constexpr std::size_t categorical_context_max_depth = 8;
inline constexpr std::size_t categorical_context_max_alphabet = 64;
inline constexpr std::size_t categorical_context_max_js_millibits = 1000;
inline constexpr bool supported_categorical_context_horizon(std::size_t horizon) noexcept {
    return horizon == 1 || horizon == 4;
}

struct CategoricalContextStates {
    std::size_t supported_contexts{};
    std::vector<std::size_t> target_counts;
    std::size_t unknown_targets{};
    std::optional<double> known_entropy_bits;
    std::string_view simple_baseline;
    std::optional<double> simple_entropy_bits;
    std::optional<double> excess_entropy_bits;
};

struct CategoricalContextCosts {
    std::size_t scored_symbols{};
    std::size_t fitted_period{};
    double iid_bits{}, persistence_bits{}, periodic_bits{}, context_bits{};
    std::array<std::size_t, categorical_context_max_depth + 1> context_depth_counts{};
    std::optional<CategoricalContextStates> states;
    [[nodiscard]] double gain_bits_per_symbol() const noexcept;
};

struct CategoricalContextResult {
    MetricStatus status;
    std::string_view reason;
    std::optional<CategoricalContextCosts> costs;
};

// Fit independent predictors on training only. Every cost scores the same
// suffix of test, using the first eight test symbols as causal context.
// Symbols are declared categorical labels in [0, alphabet_size).
[[nodiscard]] CategoricalContextResult score_categorical_context(
    std::span<const TypeId> training, std::span<const TypeId> test,
    std::size_t alphabet_size, std::size_t maximum_depth);

// Direct forecast to a target one or four samples after the origin. All
// predictors share the same targets and see no samples between origin and target.
[[nodiscard]] CategoricalContextResult score_categorical_context(
    std::span<const TypeId> training, std::span<const TypeId> test,
    std::size_t alphabet_size, std::size_t maximum_depth, std::size_t horizon);

// Request a predictive-state occupancy diagnostic with a declared JS radius.
// IID fallbacks are counted as unknown and excluded from the entropy estimate.
[[nodiscard]] CategoricalContextResult score_categorical_context(
    std::span<const TypeId> training, std::span<const TypeId> test,
    std::size_t alphabet_size, std::size_t maximum_depth, std::size_t horizon,
    std::optional<std::size_t> state_js_millibits);

}
