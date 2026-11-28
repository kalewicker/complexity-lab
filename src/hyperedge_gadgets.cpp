#include <clab/hyperedge_gadgets.hpp>

#include <algorithm>
#include <map>
#include <unordered_map>
#include <utility>

namespace clab {

RelationalSnapshot decode_hyperedge_gadgets(const RelationalSnapshot& graph,
                                           std::span<const HyperedgeGadgetType> types) {
    if (!graph.attribute_schema().empty()) {
        throw Error(ErrorCode::invalid, "hyperedge gadget decoder requires an unattributed graph");
    }
    std::unordered_map<TypeId, HyperedgeGadgetType> schema;
    for (const auto& type : types) {
        if (!schema.emplace(type.entity_type, type).second) {
            throw Error(ErrorCode::invalid, "duplicate hyperedge gadget entity type");
        }
    }

    struct GadgetPort {
        std::uint32_t position;
        PortRow semantic_port;
    };
    struct Gadget {
        HyperedgeGadgetType type;
        std::vector<GadgetPort> ports;
    };
    std::vector<EntityRow> entities;
    std::map<EntityId, Gadget> gadgets;
    for (const auto& entity : graph.entities()) {
        const auto type = schema.find(entity.type);
        if (type == schema.end()) {
            entities.push_back(entity);
        } else {
            gadgets.emplace(entity.id, Gadget{type->second, {}});
        }
    }

    for (const auto& relation : graph.relations()) {
        if (relation.type != 0 || relation.ordered || relation.port_count != 2) {
            throw Error(ErrorCode::invalid, "hyperedge gadget links must be unordered binary type-0 relations");
        }
        const auto link = graph.ports().subspan(relation.first_port, 2);
        const auto a = gadgets.find(link[0].entity);
        const auto b = gadgets.find(link[1].entity);
        if ((a == gadgets.end()) == (b == gadgets.end())) {
            throw Error(ErrorCode::invalid, "hyperedge gadget link must have exactly one gadget endpoint");
        }
        const bool gadget_first = a != gadgets.end();
        auto& gadget = (gadget_first ? a : b)->second;
        const auto position = link[gadget_first ? 0 : 1].role;
        if (!gadget.type.ordered && position != 0) {
            throw Error(ErrorCode::invalid, "unordered hyperedge gadget endpoint must have role zero");
        }
        gadget.ports.push_back({position, link[gadget_first ? 1 : 0]});
    }

    std::ranges::sort(entities, {}, &EntityRow::id);
    std::vector<RelationRow> relations;
    std::vector<PortRow> ports;
    relations.reserve(gadgets.size());
    ports.reserve(graph.relations().size());
    for (auto& [id, gadget] : gadgets) {
        auto& entries = gadget.ports;
        if (gadget.type.ordered) {
            std::ranges::sort(entries, {}, &GadgetPort::position);
            for (std::size_t i = 0; i < entries.size(); ++i) {
                if (entries[i].position != i) {
                    throw Error(ErrorCode::invalid, "ordered hyperedge gadget positions must be dense and unique");
                }
            }
        } else {
            std::ranges::sort(entries, {}, [](const GadgetPort& entry) {
                return std::pair{entry.semantic_port.entity, entry.semantic_port.role};
            });
        }
        // The binary source uses two ports per link and u32 port offsets,
        // so the number of decoded ports is representable by u32.
        relations.push_back({id, gadget.type.relation_type, static_cast<std::uint32_t>(ports.size()),
                             static_cast<std::uint32_t>(entries.size()), gadget.type.ordered});
        for (const auto& entry : entries) {
            ports.push_back(entry.semantic_port);
        }
    }
    return RelationalSnapshot(entities, relations, ports);
}

}
