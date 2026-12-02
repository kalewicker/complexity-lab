// Project one normalized field through the production quantizer.
#include <clab/field_quantization.hpp>

#include <iomanip>
#include <iostream>
#include <limits>
#include <vector>

int main() {
    unsigned bits;
    if (!(std::cin >> bits)) {
        std::cerr << "Expected bit depth followed by field samples\n";
        return 2;
    }
    std::vector<double> samples;
    while ((std::cin >> std::ws).peek() != std::char_traits<char>::eof()) {
        double value;
        if (!(std::cin >> value)) {
            std::cerr << "Expected numeric field samples\n";
            return 2;
        }
        samples.push_back(value);
    }
    if (!std::cin.eof() || samples.empty()) {
        std::cerr << "Expected a nonempty numeric field\n";
        return 2;
    }
    try {
        const clab::FieldQuantizer quantizer(0., 1., bits);
        const auto result = quantizer.encode(samples);
        std::cout << result.clipped_low << ' ' << result.clipped_high << ' '
                  << result.nan_count << ' ' << result.infinite_count << '\n';
        std::cout << std::setprecision(std::numeric_limits<double>::max_digits10);
        if (result.snapshot) {
            for (const auto label : result.snapshot->symbols()) {
                std::cout << label << ' ' << quantizer.midpoint(label) << '\n';
            }
        }
        return std::cout ? 0 : 1;
    } catch (const clab::Error& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
