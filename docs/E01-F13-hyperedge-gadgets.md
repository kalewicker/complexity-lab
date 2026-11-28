# F13 common view for graph-encoded hyperedges

`clab::decode_hyperedge_gadgets` reconstructs a typed relational snapshot from a declared incidence graph convention. A caller supplies a map from reserved gadget entity types to relation types and ordered or unordered semantics. Each gadget entity becomes one hyperedge, with the gadget ID as the relation ID. Each unordered binary type-0 link must connect one gadget to one ordinary entity. The ordinary endpoint's role becomes the semantic port role. The gadget endpoint's role specifies a dense zero-based position for ordered hyperedges and must be zero for unordered hyperedges. [Protocol](../protocols/E01-F13-hyperedge-gadgets.json)

The decoder sorts entity and relation rows by ID. It preserves ordered port positions, sorts unordered ports by entity and role, and retains repeated ports and empty hyperedges. It rejects attributes, ambiguous type mappings, invalid links, and missing or duplicate ordered positions. The adapter is available through the existing `clab::observation` package.

## Verification

The fixture encoded two arity-three relations and one empty relation over four ordinary entities. One nonempty relation was ordered and the other was unordered. Both included a repeated endpoint. Decoding the scrambled binary graph recovered the native type codes, roles, multiplicities, and order. With common metadata, the decoded snapshot serialized to the exact native CLTR bytes. Every Tier-0 relational score agreed after decoding.

| Representation | Entities | Relations | Ports | Components | CLTR snapshot payload |
|---|---:|---:|---:|---:|---:|
| Native or decoded hypergraph | 4 | 3 | 6 | 2 | 204 bytes |
| Binary gadget graph | 7 | 6 | 12 | 3 | 384 bytes |

The gadget graph used 180 additional payload bytes. Its isolated empty-relation gadget added one raw graph component. In this convention, each semantic relation contributes a gadget entity and each semantic port contributes a two-port link. These costs describe stored observation rows and payloads. Engine memory, runtime, and dynamical equivalence remain open.

This is a static F13 result for the declared incidence convention. The adapter relies on the caller's type map and supports unattributed snapshots. [G1 status](G1-status.md)
