"""Run and audit the registered F10/F18 authored motif histories."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from calibrate_motifs import write_json
from motif_history import INPUT_SCHEMA, MODEL, read_history


PROTOCOL_PATH = Path(__file__).resolve().parents[1] / "protocols/E01-F10-F18-motif-history.json"
PROTOCOL_BYTES = PROTOCOL_PATH.read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
SCALES = PROTOCOL["scales"]
SCHEDULE = PROTOCOL["schedule"]
POLICY = PROTOCOL["policy"]
WEIGHTS = PROTOCOL["weights"]
STATUSES = ("verified", "failed", "unresolved", "unstarted")


def digest(data):
    return sha256(data).hexdigest()


def design(mode):
    slots = []
    for i in range(PROTOCOL["rosters"][mode]):
        seed = digest(f"{PROTOCOL['protocol']}\n{mode}\n{i}".encode())
        slots.append({"id": f"group-{i:03}", "seed": seed})
    return {"protocol_sha256": digest(PROTOCOL_BYTES), "mode": mode, "slots": slots,
            "scales": SCALES, "checkpoints": len(SCHEDULE)}


def fixture(slot, scale):
    base = int(slot["seed"][:8], 16) & ~15
    patterns = {"A": [base, base + 1], "B": [base + 2, base + 3, base + 4]}
    header = {"schema": INPUT_SCHEMA, "scope": f"{slot['id']}-{scale}", "model": MODEL, "policy": POLICY}
    records = [header]
    for step in SCHEDULE:
        checkpoint = step["checkpoint"]
        items = [{"pattern": patterns[key], "support_id": token,
                  "occurrence_ids": [f"{checkpoint}-{key}-{index}" for index in range(scale)]}
                 for key, token in step["support"].items()]
        if int(slot["seed"][checkpoint], 16) % 2:
            items.reverse()
        records.append({"checkpoint": checkpoint, "coverage": step["coverage"], "motifs": items})
    return b"".join((json.dumps(row, sort_keys=True) + "\n").encode() for row in records), patterns


def totals(keys):
    return {"types": len(keys), "definition_bits": sum(WEIGHTS[key] for key in keys)}


def compare(report, patterns, scale):
    aliases = {tuple(pattern): alias for alias, pattern in patterns.items()}
    identity = {alias: digest(json.dumps([MODEL, pattern], separators=(",", ":")).encode())
                for alias, pattern in patterns.items()}
    ids = {value: key for key, value in identity.items()}
    if len(report["windows"]) != len(SCHEDULE):
        raise ValueError("history lost a registered checkpoint")
    archive = {}
    seen = {key: [] for key in patterns}
    supported = {key: set() for key in patterns}
    observed_active = {}
    for window, step in zip(report["windows"], SCHEDULE):
        checkpoint = step["checkpoint"]
        covered = step["coverage"] == "complete"
        present = step["support"]
        active = {key for key in patterns if step["states"].get(key) == "active"} if covered else None
        prior = observed_active.get(checkpoint - POLICY["retention_lag"])
        retained = active & prior if active is not None and prior is not None else None
        observed_active[checkpoint] = active
        for key, token in present.items():
            seen[key].append(checkpoint)
            supported[key].add(token)
        for event in step["events"]:
            if event.startswith("confirmed:"):
                archive[event.split(":")[1]] = checkpoint
        expected_active = totals(active) if active is not None else None
        expected_retained = totals(retained) if retained is not None else None
        if (window["checkpoint"], window["coverage"], window["active"], window["archived"],
                window["retained_at_lag"]) != (checkpoint, step["coverage"], expected_active,
                                               totals(set(archive)), expected_retained):
            raise ValueError(f"checkpoint {checkpoint} has incorrect coverage or history totals")
        events = [f"{event['kind']}:{ids[event['id']]}" for event in window["events"]]
        if sorted(events) != sorted(step["events"]):
            raise ValueError(f"checkpoint {checkpoint} has incorrect lifecycle events")
        actual = {aliases[tuple(motif["pattern"])]: motif for motif in window["motifs"]}
        if actual.keys() != step["states"].keys() or len(actual) != len(window["motifs"]):
            raise ValueError(f"checkpoint {checkpoint} has incorrect type identities")
        for key, state in step["states"].items():
            motif = actual[key]
            absences = (sum(row["coverage"] == "complete" and key not in row["support"]
                            for row in SCHEDULE[seen[key][-1] + 1:checkpoint + 1]) if key in archive else 0)
            expected = {"id": identity[key], "pattern": patterns[key], "definition_bits": WEIGHTS[key],
                        "first_seen": seen[key][0], "last_seen": seen[key][-1], "state": state,
                        "confirmed_at": archive.get(key), "support_windows": len(supported[key]),
                        "complete_absences": min(absences, POLICY["retire_after_complete_absences"]),
                        "occurrences": (scale if key in present else 0) if covered else None}
            if motif != expected:
                raise ValueError(f"checkpoint {checkpoint} has incorrect motif record for {key}")


def audit_cell(directory, slot, scale):
    if not directory.exists():
        return {"status": "unstarted"}
    path = directory / "windows.jsonl"
    try:
        data, patterns = fixture(slot, scale)
        if path.read_bytes() != data:
            raise ValueError("support stream differs from the registered fixture")
        result = read_history(path)
    except (KeyError, OSError, TypeError, ValueError) as error:
        return {"status": "unresolved", "reason": str(error)}
    try:
        compare(result, patterns, scale)
    except (KeyError, TypeError, ValueError) as error:
        return {"status": "failed", "reason": str(error)}
    return {"status": "verified", "stream_sha256": digest(data),
            "history_sha256": digest(json.dumps(result, sort_keys=True).encode()), "checkpoints": len(SCHEDULE)}


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in PROTOCOL["rosters"] or manifest != design(mode):
        raise ValueError("archive differs from the registered motif history roster")
    worlds = [slot | {"scales": {str(scale): audit_cell(output / slot["id"] / str(scale), slot, scale)
                                for scale in SCALES}} for slot in manifest["slots"]]
    by_scale = {}
    for scale in map(str, SCALES):
        counts = Counter(world["scales"][scale]["status"] for world in worlds)
        by_scale[scale] = {status: counts[status] for status in STATUSES}
    passed = all(counts["verified"] == len(worlds) for counts in by_scale.values())
    return {"manifest": manifest, "worlds": worlds, "by_scale": by_scale, "pass": passed}


def run(mode, output):
    manifest = design(mode)
    output.mkdir()
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        for scale in SCALES:
            directory = output / slot["id"] / str(scale)
            directory.mkdir(parents=True)
            data, _ = fixture(slot, scale)
            (directory / "windows.jsonl").write_bytes(data)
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
