#pragma once

#include <clab/observation.hpp>

namespace clab {

struct HyperedgeGadgetType {
    TypeId entity_type;
    TypeId relation_type;
    bool ordered;
};

// Decode a graph whose unordered binary type-0 links connect one reserved
// gadget entity to one ordinary entity. Gadget endpoint roles are zero for
// unordered ports and dense zero-based positions for ordered ports. Roles
// on ordinary endpoints become semantic port roles. Gadget IDs become relation
// IDs. The result is sorted by IDs, with unordered ports sorted by entity and
// role. The input must have no attributes. Invalid inputs throw ErrorCode::invalid.
[[nodiscard]] RelationalSnapshot decode_hyperedge_gadgets(
    const RelationalSnapshot& graph, std::span<const HyperedgeGadgetType> types);

}
