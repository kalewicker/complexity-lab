#pragma once

#include <clab/observation.hpp>

namespace clab {

struct QuantizedField {
    std::optional<Snapshot> snapshot;
    std::size_t clipped_low{}, clipped_high{}, nan_count{}, infinite_count{};
};

// Uniform bins over a caller-declared physical range with 1 to 32 label bits.
// Finite values outside the range are clipped and counted. A nonfinite sample
// prevents projection of the whole field, and the counts remain available.
class FieldQuantizer {
public:
    FieldQuantizer(double lower, double upper, unsigned bits);
    [[nodiscard]] QuantizedField encode(std::span<const double> samples) const;
    [[nodiscard]] double midpoint(TypeId label) const;

private:
    double lower_, upper_, width_;
    std::uint64_t bins_;
};

}
