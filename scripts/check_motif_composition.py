"""Exercise the F09 chain and F16 wrapper control on registered motifs."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from calibrate_motifs import FrameRandom, write_json
from motif_composition import INPUT_SCHEMA, score
from motif_history import MODEL, categorical_definition


PROTOCOL_PATH = Path(__file__).resolve().parents[1] / "protocols/E01-F09-F16-composition.json"
PROTOCOL_BYTES = PROTOCOL_PATH.read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
SCALES = PROTOCOL["copies_per_window"]
CONDITIONS = PROTOCOL["conditions"]
WIDTH = PROTOCOL["reference_bits"]


def digest(data):
    return sha256(data).hexdigest()


def design(mode):
    slots = [{"id": f"group-{i:03}", "seed": digest(f"{PROTOCOL['protocol']}\n{mode}\n{i}".encode())}
             for i in range(PROTOCOL["rosters"][mode])]
    return {"protocol_sha256": digest(PROTOCOL_BYTES), "mode": mode, "slots": slots,
            "scales": SCALES, "conditions": CONDITIONS}


def fixture(slot, copies, condition):
    config = CONDITIONS[condition]
    base = int(slot["seed"][:8], 16) & ~15
    leaves = []
    for index, name in enumerate("ABCDEF"):
        pattern = [base + 2 * index, base + 2 * index + 1]
        identity, bits = categorical_definition(pattern)
        leaves.append({"name": name, "pattern": pattern, "id": identity, "definition_bits": bits})
    candidates = []
    previous = "A"
    for level in range(2, config["raw_depth"] + 1):
        name = f"level-{level}"
        children = [previous] if condition == "wrappers" else [previous, "ABCD"[level - 1]]
        candidates.append({"name": name, "children": children})
        previous = name

    rng = FrameRandom(slot["seed"])

    def stream(depth, reverse=False):
        tile = list("ABCD"[:depth])
        if reverse:
            tile.reverse()
        return [token for _ in range(copies) for token in tile + ["EF"[rng.below(2)]]]

    return {"schema": INPUT_SCHEMA, "leaf_model": MODEL, "reference_bits": WIDTH,
            "leaves": leaves, "candidates": candidates,
            "training": stream(config["train_depth"]),
            "heldout": stream(config["test_depth"], reverse=condition == "training_only")}


def expected_cost(copies, depth, rule_count):
    def gamma_width(n):
        return 2 * n.bit_length() - 1

    tokens = copies * (depth + 1 - rule_count)
    model = gamma_width(rule_count + 1) + rule_count * (3 + 2 * WIDTH)
    return model + gamma_width(tokens + 1) + WIDTH * tokens


def verify(report, condition, copies):
    expected = CONDITIONS[condition]
    for field in ("raw_depth", "trained_depth", "supported_depth"):
        if report[field] != expected[field]:
            raise ValueError(f"unexpected {field}")
    train_depth, test_depth = expected["train_depth"], expected["test_depth"]
    fitted = expected["trained_depth"] - 1
    supported = expected["supported_depth"] - 1
    if condition == "wrappers":
        if [row["status"] for row in report["rules"]] != ["singleton_wrapper"] * 3:
            raise ValueError("wrapper acquired training or held-out evidence")
    else:
        for stage, row in enumerate(report["rules"], start=1):
            before = expected_cost(copies, train_depth, stage - 1)
            after = expected_cost(copies, train_depth, stage)
            if row["train_hits"] != copies or row["train_gain_bits"] != before - after:
                raise ValueError("training placements or marginal cost differ from fixture")
            if condition == "training_only":
                if row["test_hits"] != 0 or row["test_gain_bits"] != -row["model_bits"] or row["status"] != "no_heldout_gain":
                    raise ValueError("reversed held-out tiles acquired support")
            else:
                before = expected_cost(copies, test_depth, stage - 1)
                after = expected_cost(copies, test_depth, stage)
                if row["test_hits"] != copies or row["test_gain_bits"] != before - after or row["status"] != "supported":
                    raise ValueError("held-out placements or gain differ from fixture")
    base = expected_cost(copies, test_depth, 0)
    supported_cost = expected_cost(copies, test_depth, supported)
    if condition == "training_only":
        expected_test = base + sum(row["model_bits"] for row in report["rules"])
    else:
        expected_test = expected_cost(copies, test_depth, fitted)
    if (report["base_heldout_bits"], report["supported_heldout_bits"], report["supported_gain_bits"],
            report["training_code"]["bits"], report["heldout_code"]["bits"]) != (
            base, supported_cost, base - supported_cost, expected_cost(copies, train_depth, fitted), expected_test):
        raise ValueError("full fitted or supported code lengths differ from fixture")


def audit_case(path, slot, copies, condition):
    if not path.parent.exists():
        return {"status": "unstarted"}
    try:
        body = path.read_bytes()
        data = json.loads(body)
        if data != fixture(slot, copies, condition):
            raise ValueError("composition fixture differs from the registered input")
        result = score(data)
    except (KeyError, OSError, TypeError, ValueError) as error:
        return {"status": "unresolved", "reason": str(error)}
    try:
        verify(result, condition, copies)
    except (KeyError, TypeError, ValueError) as error:
        return {"status": "failed", "reason": str(error)}
    return {"status": "verified", "input_sha256": digest(body), **result}


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in PROTOCOL["rosters"] or manifest != design(mode):
        raise ValueError("archive differs from the registered composition roster")
    worlds = []
    for slot in manifest["slots"]:
        cells = {str(copies): {name: audit_case(output / slot["id"] / str(copies) / name / "input.json",
                                                slot, copies, name) for name in CONDITIONS} for copies in SCALES}
        worlds.append(slot | {"scales": cells})
    statuses = ("verified", "failed", "unresolved", "unstarted")
    summary = {}
    for scale in map(str, SCALES):
        summary[scale] = {}
        for condition in CONDITIONS:
            counts = Counter(world["scales"][scale][condition]["status"] for world in worlds)
            summary[scale][condition] = {status: counts[status] for status in statuses}
    passed = all(counts["verified"] == len(worlds) for scale in summary.values() for counts in scale.values())
    return {"manifest": manifest, "worlds": worlds, "by_scale": summary, "pass": passed}


def run(mode, output):
    manifest = design(mode)
    output.mkdir()
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        for copies in SCALES:
            for name in CONDITIONS:
                path = output / slot["id"] / str(copies) / name / "input.json"
                path.parent.mkdir(parents=True)
                write_json(path, fixture(slot, copies, name))
    report = audit(output)
    write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("plan")
    for mode in PROTOCOL["rosters"]:
        commands.add_parser(mode).add_argument("--out", type=Path, required=True)
    commands.add_parser("audit").add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            result = design("development")
        elif args.mode == "audit":
            result = audit(args.archive)
        else:
            result = run(args.mode, args.out)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
