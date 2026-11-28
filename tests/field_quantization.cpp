#include <clab/evaluator.hpp>
#include <clab/field_quantization.hpp>
#include <clab/trace.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <limits>
#include <numeric>
#include <set>
#include <sstream>
#include <stdexcept>

namespace {
void require(bool ok, const char* message) {
    if (!ok) {
        throw std::runtime_error(message);
    }
}

template<class Function>
void invalid(Function action) {
    try {
        action();
    } catch (const clab::Error& error) {
        require(error.code() == clab::ErrorCode::invalid, "unexpected field quantizer error code");
        return;
    }
    throw std::runtime_error("invalid field quantizer input accepted");
}

void check_domain() {
    using clab::FieldQuantizer;
    const auto nan = std::numeric_limits<double>::quiet_NaN();
    const auto inf = std::numeric_limits<double>::infinity();
    const auto large = std::numeric_limits<double>::max();
    invalid([&] { (void)FieldQuantizer(nan, 1, 4); });
    invalid([&] { (void)FieldQuantizer(0, inf, 4); });
    invalid([&] { (void)FieldQuantizer(-large, large, 4); });
    invalid([] { (void)FieldQuantizer(1, -1, 4); });
    invalid([] { (void)FieldQuantizer(0, 0, 4); });
    invalid([] { (void)FieldQuantizer(0, 1, 0); });
    invalid([] { (void)FieldQuantizer(0, 1, 33); });
    const FieldQuantizer quantizer(-2, 2, 4);
    const auto clipped = quantizer.encode(std::array{-3., -2., -1.75, 0., 2., 3.});
    require(clipped.snapshot && clipped.clipped_low == 1 && clipped.clipped_high == 1 &&
            clipped.nan_count == 0 && clipped.infinite_count == 0, "field clipping accounting");
    require(std::ranges::equal(clipped.snapshot->symbols(), std::array{0u, 0u, 1u, 8u, 15u, 15u}),
            "field bounds and half-open bin edges");
    require(quantizer.midpoint(0) == -1.875 && quantizer.midpoint(15) == 1.875,
            "field midpoint reconstruction");
    invalid([&] { (void)quantizer.midpoint(16); });
    const auto missing = quantizer.encode(std::array{nan, -inf, -3.0, inf, 3.0});
    require(!missing.snapshot && missing.nan_count == 1 && missing.infinite_count == 2 &&
            missing.clipped_low == 1 && missing.clipped_high == 1, "nonfinite field withholding and counts");
    const auto wide = FieldQuantizer(0, 1, 32).encode(std::array{0., 1.});
    require(wide.snapshot && std::ranges::equal(wide.snapshot->symbols(), std::array{0u, 0xffffffffu}),
            "full u32 field label range");
}

std::vector<double> triangular_field(std::size_t sites, std::size_t frequency) {
    std::vector<double> field(sites);
    for (std::size_t i = 0; i < sites; ++i) {
        const auto phase = static_cast<double>((i * frequency) % sites) / static_cast<double>(sites);
        field[i] = 1.0 - std::abs(2.0 * phase - 1.0);
    }
    return field;
}

double lag_correlation(std::span<const double> field, std::size_t lag) {
    const auto mean = std::accumulate(field.begin(), field.end(), 0.0) / static_cast<double>(field.size());
    double covariance = 0, variance = 0;
    for (std::size_t i = 0; i < field.size(); ++i) {
        const auto centered = field[i] - mean;
        covariance += centered * (field[(i + lag) % field.size()] - mean);
        variance += centered * centered;
    }
    require(variance > 0, "field test needs nonconstant variance");
    return covariance / variance;
}

struct FieldRow {
    std::size_t sites, frequency;
    unsigned bits;
    std::size_t native_levels, observed_bins;
    double native_lag, reconstructed_lag, maximum_error, rmse;
};
}

void field_quantization_fixtures(const std::filesystem::path& directory) {
    check_domain();
    const auto path = directory / "f14-field.cltr";
    clab::TraceWriter writer(path, {"f14-diagnostics", "categorical-u32", "step", false, false});
    std::vector<FieldRow> rows;
    for (const std::size_t sites : {64, 128, 256}) {
        for (const unsigned bits : {4, 8, 16}) {
            std::array<double, 2> correlations{};
            const clab::FieldQuantizer quantizer(0, 1, bits);
            for (std::size_t i = 0; i < correlations.size(); ++i) {
                const std::size_t frequency = i == 0 ? 1 : 5;
                const auto field = triangular_field(sites, frequency);
                const auto quantized = quantizer.encode(field);
                require(quantized.snapshot && !quantized.clipped_low && !quantized.clipped_high,
                        "analytic field is within the registered quantization range");
                const auto labels = quantized.snapshot->symbols();
                std::vector<double> reconstructed;
                reconstructed.reserve(sites);
                double maximum_error = 0, squared_error = 0;
                for (std::size_t site = 0; site < sites; ++site) {
                    reconstructed.push_back(quantizer.midpoint(labels[site]));
                    const auto error = std::abs(field[site] - reconstructed.back());
                    maximum_error = std::max(maximum_error, error);
                    squared_error += error * error;
                }
                const auto native = lag_correlation(field, sites / 8);
                correlations[i] = lag_correlation(reconstructed, sites / 8);
                const auto exact = i == 0 ? 0.6875 : -0.6875;
                require(std::abs(native - exact) <= 0.005 && std::abs(correlations[i] - exact) <= 0.05,
                        "field correlation exceeded the registered analytic tolerance");
                require(maximum_error <= std::ldexp(0.5, -static_cast<int>(bits)),
                        "field reconstruction exceeded half a bin");
                const auto sequence = rows.size();
                writer.append({{sequence, double(sequence), sequence}, *quantized.snapshot});
                rows.push_back({sites, frequency, bits, std::set(field.begin(), field.end()).size(),
                                std::set(labels.begin(), labels.end()).size(), native, correlations[i],
                                maximum_error, std::sqrt(squared_error / static_cast<double>(sites))});
            }
            require(correlations[0] > correlations[1], "field ordering changed with quantization or resolution");
        }
    }
    writer.finish();
    clab::TraceReader reader(path);
    const std::array<std::string_view, 1> selected{"state.shannon_bits_per_symbol.v1"};
    std::vector<double> entropy;
    clab::evaluate(reader, [&](const clab::MetricRow& row) {
        require(row.status == clab::MetricStatus::valid && row.id == selected[0] && row.value &&
                row.stamp && row.stamp->sequence == entropy.size(), "field entropy row alignment");
        entropy.push_back(std::get<double>(*row.value));
    }, {}, selected);
    require(reader.status() == clab::TraceStatus::complete && entropy.size() == rows.size(),
            "missing field entropy observations");
    for (std::size_t i = 0; i < rows.size(); i += 2) {
        require(entropy[i] == entropy[i+1], "entropy changed within a matched-histogram field pair");
    }
    std::ostringstream output;
    output << std::setprecision(12);
    for (std::size_t i = 0; i < rows.size(); ++i) {
        const auto& row = rows[i];
        output << "F14," << row.sites << ',' << row.bits << ',' << row.frequency << ',' << row.native_levels << ','
               << row.observed_bins << ',' << row.native_lag << ',' << row.reconstructed_lag << ','
               << row.maximum_error << ',' << row.rmse << ',' << entropy[i] << '\n';
    }
    std::cout << output.str();
}
