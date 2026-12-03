"""Run the registered training-only composition discovery fixture."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from calibrate_motifs import FrameRandom, write_json
from motif_composition import INPUT_SCHEMA, discover
from motif_history import MODEL, categorical_definition


PROTOCOL = Path(__file__).resolve().parents[1] / "protocols/E01-F09-learned-composition.json"
PROTOCOL_BYTES = PROTOCOL.read_bytes()
DESIGN = json.loads(PROTOCOL_BYTES)
CONDITIONS = DESIGN["conditions"]
SCALES = DESIGN["copies_per_window"]
MAX_RULES = DESIGN["maximum_rules"]
STATUS = ("verified", "failed", "unresolved", "unstarted")


def digest(data):
    return sha256(data).hexdigest()


def plan(mode):
    return {"protocol_sha256": digest(PROTOCOL_BYTES), "mode": mode, "scales": SCALES,
            "conditions": CONDITIONS, "slots": [
                {"id": f"group-{i:03}", "seed": digest(f"{DESIGN['protocol']}\n{mode}\n{i}".encode())}
                for i in range(DESIGN["rosters"][mode])]}


def fixture(slot, copies, condition):
    start = int(slot["seed"][:8], 16) & ~255
    names = list("ABCD") + [f"S{i:02}" for i in range(max(SCALES))]
    leaves = []
    for i, name in enumerate(names):
        pattern = [start + 2 * i, start + 2 * i + 1]
        identity, cost = categorical_definition(pattern)
        leaves.append({"name": name, "pattern": pattern, "id": identity, "definition_bits": cost})

    rng = FrameRandom(slot["seed"])

    def stream(tile):
        separators = names[4:]
        rng.shuffle(separators)
        return [name for separator in separators[:copies] for name in [*tile, separator]]

    tile = names[:CONDITIONS[condition]["tile_width"]]
    training = stream(tile)
    heldout = stream(tile[::-1] if condition == "training_only" else tile)
    if condition == "shuffled":
        rng.shuffle(training)
        rng.shuffle(heldout)
    return {"schema": INPUT_SCHEMA, "leaf_model": MODEL, "reference_bits": DESIGN["reference_bits"],
            "leaves": leaves, "candidates": [], "training": training, "heldout": heldout}


def audit_case(path, slot, copies, condition):
    if not path.parent.exists():
        return {"status": "unstarted"}
    try:
        payload = path.read_bytes()
        data = json.loads(payload)
        if data != fixture(slot, copies, condition):
            raise ValueError("fixture differs from registration")
        result = discover(data, MAX_RULES)
    except (KeyError, OSError, TypeError, ValueError) as error:
        return {"status": "unresolved", "reason": str(error)}
    expected = CONDITIONS[condition]
    status = "verified" if all(result[key] == expected[key] for key in ("trained_depth", "supported_depth")
                               if key in expected) else "failed"
    return {"status": status, "input_sha256": digest(payload), **result}


def summarize(worlds):
    report = {}
    for copies in map(str, SCALES):
        report[copies] = {}
        for condition in CONDITIONS:
            outcomes = [row["scales"][copies][condition] for row in worlds]
            counts = Counter(case["status"] for case in outcomes)
            gained = [case for case in outcomes if "supported_depth" in case]
            report[copies][condition] = {
                "counts": {key: counts[key] for key in STATUS},
                "trained_depths": dict(Counter(str(case["trained_depth"]) for case in gained)),
                "supported_depths": dict(Counter(str(case["supported_depth"]) for case in gained)),
            }
    return report


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in DESIGN["rosters"] or manifest != plan(mode):
        raise ValueError("archive differs from the registered roster")
    worlds = []
    for slot in manifest["slots"]:
        results = {str(copies): {
            condition: audit_case(output / slot["id"] / str(copies) / condition / "input.json",
                                  slot, copies, condition) for condition in CONDITIONS} for copies in SCALES}
        worlds.append(slot | {"scales": results})
    summary = summarize(worlds)
    passed = all(row["counts"]["verified"] == len(worlds) for group in summary.values() for row in group.values())
    return {"manifest": manifest, "worlds": worlds, "by_scale": summary, "registered_checks_pass": passed}


def run(mode, output):
    manifest = plan(mode)
    output.mkdir()
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        for copies in SCALES:
            for condition in CONDITIONS:
                directory = output / slot["id"] / str(copies) / condition
                directory.mkdir(parents=True)
                write_json(directory / "input.json", fixture(slot, copies, condition))
    report = audit(output)
    write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("plan")
    for mode in DESIGN["rosters"]:
        commands.add_parser(mode).add_argument("--out", type=Path, required=True)
    commands.add_parser("audit").add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            result = plan("development")
        elif args.mode == "audit":
            result = audit(args.archive)
        else:
            result = run(args.mode, args.out)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
