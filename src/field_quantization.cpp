#include <clab/field_quantization.hpp>

#include <algorithm>
#include <cmath>

namespace clab {

FieldQuantizer::FieldQuantizer(double lower, double upper, unsigned bits)
    : lower_(lower), upper_(upper), width_(upper - lower), bins_(0) {
    if (!std::isfinite(lower) || !std::isfinite(upper) || !std::isfinite(width_) ||
        !(width_ > 0) || bits == 0 || bits > 32) {
        throw Error(ErrorCode::invalid, "invalid field quantization range or bit depth");
    }
    bins_ = std::uint64_t{1} << bits;
}

QuantizedField FieldQuantizer::encode(std::span<const double> samples) const {
    QuantizedField result;
    std::vector<TypeId> labels;
    labels.reserve(samples.size());
    for (const auto sample : samples) {
        if (std::isnan(sample)) {
            ++result.nan_count;
        } else if (!std::isfinite(sample)) {
            ++result.infinite_count;
        } else {
            result.clipped_low += sample < lower_;
            result.clipped_high += sample > upper_;
            const auto position = (std::clamp(sample, lower_, upper_) - lower_) / width_;
            const auto bin = std::min(static_cast<std::uint64_t>(position * static_cast<double>(bins_)),
                                      bins_ - 1);
            labels.push_back(static_cast<TypeId>(bin));
        }
    }
    if (!result.nan_count && !result.infinite_count) {
        result.snapshot.emplace(labels);
    }
    return result;
}

double FieldQuantizer::midpoint(TypeId label) const {
    if (label >= bins_) {
        throw Error(ErrorCode::invalid, "label outside field quantization range");
    }
    const auto fraction = (static_cast<double>(label) + 0.5) / static_cast<double>(bins_);
    return std::lerp(lower_, upper_, fraction);
}

}
