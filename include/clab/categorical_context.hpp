#pragma once

#include <clab/evaluator.hpp>

namespace clab {

inline constexpr std::size_t categorical_context_symbol_limit = 4096;
inline constexpr std::size_t categorical_context_max_depth = 8;
inline constexpr std::size_t categorical_context_max_alphabet = 64;
inline constexpr bool supported_categorical_context_horizon(std::size_t horizon) noexcept {
    return horizon == 1 || horizon == 4;
}

struct CategoricalContextCosts {
    std::size_t scored_symbols{};
    std::size_t fitted_period{};
    double iid_bits{}, persistence_bits{}, periodic_bits{}, context_bits{};
    std::array<std::size_t, categorical_context_max_depth + 1> context_depth_counts{};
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

}
