#include <clab/evaluator.hpp>
#include <clab/hyperedge_gadgets.hpp>
#include <clab/trace.hpp>

#include <algorithm>
#include <array>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <tuple>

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
        require(error.code() == clab::ErrorCode::invalid, "unexpected gadget error code");
        return;
    }
    throw std::runtime_error("invalid hyperedge gadget graph accepted");
}

constexpr std::array types{
    clab::HyperedgeGadgetType{90, 5, true}, clab::HyperedgeGadgetType{91, 7, false},
};
constexpr std::array<clab::EntityRow, 7> entities{{
    {101, 91}, {30, 1}, {40, 3}, {100, 90}, {20, 2}, {10, 1}, {102, 91},
}};
constexpr std::array<clab::RelationRow, 6> links{{
    {6, 0, 0, 2, false}, {2, 0, 2, 2, false}, {5, 0, 4, 2, false},
    {1, 0, 6, 2, false}, {3, 0, 8, 2, false}, {4, 0, 10, 2, false},
}};
constexpr std::array<clab::PortRow, 12> graph_ports{{
    {30, 1}, {100, 2}, {101, 0}, {20, 8}, {10, 4}, {100, 1},
    {20, 8}, {101, 0}, {100, 0}, {30, 2}, {101, 0}, {10, 3},
}};

void reject_invalid_gadgets(const clab::RelationalSnapshot& graph) {
    using clab::decode_hyperedge_gadgets;
    const std::array ambiguous{types[0], clab::HyperedgeGadgetType{90, 8, false}};
    invalid([&] { (void)decode_hyperedge_gadgets(graph, ambiguous); });
    auto wrong_links = links;
    wrong_links.front().type = 1;
    invalid([&] { (void)decode_hyperedge_gadgets({entities, wrong_links, graph_ports}, types); });
    wrong_links = links;
    wrong_links.front().ordered = true;
    invalid([&] { (void)decode_hyperedge_gadgets({entities, wrong_links, graph_ports}, types); });
    wrong_links = links;
    wrong_links.back().port_count = 1;
    const auto fewer_ports = std::span(graph_ports).first(graph_ports.size() - 1);
    invalid([&] { (void)decode_hyperedge_gadgets({entities, wrong_links, fewer_ports}, types); });

    const auto rejects_port = [](std::size_t offset, clab::PortRow replacement) {
        auto wrong_ports = graph_ports;
        wrong_ports[offset] = replacement;
        invalid([&] { (void)decode_hyperedge_gadgets({entities, links, wrong_ports}, types); });
    };
    rejects_port(0, {101, 0}); // Both endpoints are gadgets.
    rejects_port(1, {20, 0});  // Neither endpoint is a gadget.
    rejects_port(2, {101, 1}); // Unordered gadget endpoint.
    rejects_port(1, {100, 3}); // Missing position 2.
    rejects_port(1, {100, 0}); // Duplicate position 0.

    const std::array schema{clab::AttributeDescriptor{
        clab::AttributeOwner::relation, "weight", false, clab::CategoricalAttribute{{"x"}},
    }};
    const std::array attributes{clab::AttributeColumn(links.size())};
    const clab::RelationalSnapshot attributed(entities, links, graph_ports, attributes, schema);
    invalid([&] { (void)decode_hyperedge_gadgets(attributed, types); });
}

std::vector<char> bytes(const std::filesystem::path& path) {
    std::ifstream file(path, std::ios::binary);
    require(file.is_open(), "open hyperedge fixture");
    return {std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
}

using Score = std::tuple<std::string, std::optional<clab::TypeId>, std::uint64_t>;
std::pair<std::vector<Score>, std::uint32_t> score_fixture(const std::filesystem::path& path) {
    std::uint32_t payload_bytes = 0;
    clab::TraceReader reader(path, clab::TraceMode::strict, {}, [&](const clab::ChunkIndexEntry& row) {
        if (row.type == 4) {
            require(row.version == 1 && payload_bytes == 0, "unexpected hyperedge fixture chunk");
            payload_bytes = row.payload_bytes;
        }
    });
    std::vector<Score> scores;
    clab::evaluate(reader, [&](const clab::MetricRow& row) {
        if (row.id.starts_with("relational.")) {
            require(row.status == clab::MetricStatus::valid && row.stamp == clab::Stamp{} && row.value,
                    "invalid relational metric in hyperedge fixture");
            scores.emplace_back(row.id, row.symbol, std::get<std::uint64_t>(*row.value));
        }
    });
    require(reader.status() == clab::TraceStatus::complete, "incomplete hyperedge fixture");
    return {scores, payload_bytes};
}
}

void hyperedge_gadget_fixtures(const std::filesystem::path& directory) {
    const clab::RelationalSnapshot graph(entities, links, graph_ports);
    reject_invalid_gadgets(graph);
    const std::array<clab::EntityRow, 4> native_entities{{{10, 1}, {20, 2}, {30, 1}, {40, 3}}};
    const std::array<clab::RelationRow, 3> native_relations{{
        {100, 5, 0, 3, true}, {101, 7, 3, 3, false}, {102, 7, 6, 0, false},
    }};
    const std::array<clab::PortRow, 6> native_ports{{
        {30, 2}, {10, 4}, {30, 1}, {10, 3}, {20, 8}, {20, 8},
    }};
    const clab::RelationalSnapshot native(native_entities, native_relations, native_ports);
    const auto graph_path = directory / "f13-gadget-graph.cltr";
    const auto native_path = directory / "f13-native-hypergraph.cltr";
    const auto decoded_path = directory / "f13-decoded-hypergraph.cltr";
    const clab::Metadata meta{"f13", "typed-hypergraph", "step", true, false};
    clab::TraceWriter graph_writer(graph_path, {"f13", "binary-incidence", "step", true, false});
    graph_writer.append({{}, graph});
    graph_writer.finish();
    clab::TraceWriter native_writer(native_path, meta);
    native_writer.append({{}, native});
    native_writer.finish();

    clab::TraceReader reader(graph_path);
    const auto input = reader.next();
    require(input.has_value(), "missing gadget graph snapshot");
    const auto decoded = clab::decode_hyperedge_gadgets(std::get<clab::RelationalSnapshot>(input->payload), types);
    require(!reader.next() && reader.status() == clab::TraceStatus::complete, "incomplete gadget graph trace");
    require(std::ranges::equal(decoded.entities(), native_entities) &&
            std::ranges::equal(decoded.relations(), native_relations) &&
            std::ranges::equal(decoded.ports(), native_ports),
            "decoded gadget did not preserve native types, order, roles or multiplicity");
    clab::TraceWriter decoded_writer(decoded_path, meta);
    decoded_writer.append({input->stamp, decoded});
    decoded_writer.finish();
    require(bytes(decoded_path) == bytes(native_path), "decoded and native hyperedge traces differ");

    const auto [native_score, native_wire] = score_fixture(native_path);
    const auto [decoded_score, decoded_wire] = score_fixture(decoded_path);
    const auto [graph_score, graph_wire] = score_fixture(graph_path);
    require(native_score == decoded_score && native_wire == decoded_wire,
            "decoded and native hyperedge scores differ");
    require(native_wire == 204 && graph_wire == 384 && graph_score != native_score,
            "unexpected graph incidence overhead or raw scores");
    require(std::ranges::find(native_score, Score{"relational.component_count.v1", std::nullopt, 2}) !=
                native_score.end() &&
            std::ranges::find(graph_score, Score{"relational.component_count.v1", std::nullopt, 3}) !=
                graph_score.end(),
            "the raw gadget component count must include the empty-relation gadget");
}
