"""Replay F09 with a fully charged selectable residual code."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from check_learned_composition import CONDITIONS, MAX_RULES, PROTOCOL_BYTES as PARENT_BYTES, SCALES, digest, fixture, plan
from motif_composition import discover


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "protocols/E01-F09-residual-code-ablation.json"
PROTOCOL_BYTES = PROTOCOL.read_bytes()
DESIGN = json.loads(PROTOCOL_BYTES)
LEDGER = ROOT / "docs/evidence/E01-F09-learned-composition-v1-cells.jsonl"


def registered_plan(mode):
    if digest(PARENT_BYTES) != DESIGN["parent_protocol_sha256"]:
        raise ValueError("parent fixture protocol differs from registration")
    return plan("smoke" if mode == "smoke" else "development")


def originals():
    payload = LEDGER.read_bytes()
    if digest(payload) != DESIGN["parent_ledger_sha256"]:
        raise ValueError("parent development ledger differs from registration")
    rows = [json.loads(line) for line in payload.splitlines()]
    lookup = {(row["id"], row["copies"], row["condition"]): row for row in rows}
    if len(lookup) != len(rows):
        raise ValueError("parent ledger has duplicate case identities")
    return lookup


def compare(slot, copies, condition, source):
    data = fixture(slot, copies, condition)
    payload = (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()
    fixed = discover(data, MAX_RULES)
    if source is not None:
        if (source["input_sha256"] != digest(payload) or source["seed"] != slot["seed"]
                or any(source[key] != value for key, value in fixed.items())):
            raise ValueError("fixed-width result or input differs from the published parent")
    selectable = discover(data, MAX_RULES, selectable=True)
    if selectable["base_heldout_bits"] > fixed["base_heldout_bits"] + 1:
        raise ValueError("selectable baseline exceeds fixed width plus its selector")
    return {"id": slot["id"], "seed": slot["seed"], "copies": copies, "condition": condition,
            "input_sha256": digest(payload), "fixed": fixed, "selectable": selectable}


def summarize(rows):
    result = {}
    for copies in SCALES:
        result[str(copies)] = {}
        for condition in CONDITIONS:
            cells = [row for row in rows if row["copies"] == copies and row["condition"] == condition]
            result[str(copies)][condition] = {
                "pairs": len(cells),
                "depth_transitions": dict(Counter(f"{r['fixed']['supported_depth']}->{r['selectable']['supported_depth']}"
                                                  for r in cells)),
                "codes": {code: {
                    "positive_gain": sum(row[code]["supported_gain_bits"] > 0 for row in cells),
                    "trained_depths": dict(Counter(str(row[code]["trained_depth"]) for row in cells)),
                    "supported_depths": dict(Counter(str(row[code]["supported_depth"]) for row in cells)),
                    "median_gain_bits": median(row[code]["supported_gain_bits"] for row in cells),
                    "median_base_bits": median(row[code]["base_heldout_bits"] for row in cells),
                    "median_supported_bits": median(row[code]["supported_heldout_bits"] for row in cells),
                } for code in ("fixed", "selectable")},
            }
    return result


def run(mode):
    roster = registered_plan(mode)
    original = originals() if mode == "ablation" else None
    expected = {(slot["id"], copies, name) for slot in roster["slots"] for copies in SCALES for name in CONDITIONS}
    if original is not None and original.keys() != expected:
        raise ValueError("parent ledger differs from the fixed roster")
    rows = []
    for slot in roster["slots"]:
        for copies in SCALES:
            for condition in CONDITIONS:
                source = None if original is None else original[slot["id"], copies, condition]
                rows.append(compare(slot, copies, condition, source))
    return {"protocol_sha256": digest(PROTOCOL_BYTES), "mode": mode, "matched_cases": rows,
            "by_scale": summarize(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "smoke", "ablation"))
    args = parser.parse_args()
    try:
        result = registered_plan("ablation") if args.action == "plan" else run(args.action)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
