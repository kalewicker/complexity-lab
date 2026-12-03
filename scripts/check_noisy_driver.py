"""Stress F08 by degrading only the recorded driver in matched archived worlds."""

import argparse
from collections import Counter
from fractions import Fraction
from itertools import product
import json
from math import fsum, isclose, log2
from pathlib import Path
from statistics import median

from calibrate_module_dependence import PROTOCOL_BYTES as PARENT_BYTES
from calibrate_module_dependence import DRAWS, GUARD, STATUS, TEST, TRAIN, audit_case, basetable, design, loss, prepare, write_case
from calibrate_motifs import FrameRandom, encode_world, write_json
from check_module_dependence import PROTOCOL as GENERATOR, digest, trace_id, world_frames


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL_BYTES = (ROOT / "protocols/E01-F08-noisy-driver.json").read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
LEDGER = ROOT / "docs/evidence/E01-F08-dependence-calibration-v1-worlds.jsonl"
LEVELS = PROTOCOL["noise"]["numerators"]
DENOMINATOR = PROTOCOL["noise"]["denominator"]
CONDITION = "common_drive"


def stress_design(mode):
    if digest(PARENT_BYTES) != PROTOCOL["parent_protocol_sha256"]:
        raise ValueError("parent calibration protocol differs from registration")
    if LEVELS != sorted(set(LEVELS)) or LEVELS[0] != 0 or 2 * LEVELS[-1] > DENOMINATOR:
        raise ValueError("expected distinct driver error rates from zero to at most one half")
    parent = design("validation")
    if mode == "smoke":
        indices = PROTOCOL["rosters"]["smoke_group_indices"]
    else:
        selected = PROTOCOL["rosters"]["stress_group_range"]
        indices = range(selected["start"], selected["start"] + selected["count"])
    slots = []
    for index in indices:
        slot = parent["slots"][index]
        namespace = f"{PROTOCOL['protocol']}\n{mode}\n{slot['id']}\n"
        slots.append(slot | {"measurement_seed": digest((namespace + "measurement").encode()),
                             "stress_seeds": {str(k): digest((namespace + f"permutation.{k}").encode())
                                              for k in LEVELS if k}})
    return {"protocol_sha256": digest(PROTOCOL_BYTES), "parent_ledger_sha256": PROTOCOL["parent_ledger_sha256"],
            "mode": mode, "split": parent["split"], "matched_targets": parent["matched_targets"],
            "draws_per_perturbed_case": DRAWS, "levels": [[k, DENOMINATOR] for k in LEVELS], "slots": slots}


def parent_ledger():
    data = LEDGER.read_bytes()
    if digest(data) != PROTOCOL["parent_ledger_sha256"]:
        raise ValueError("parent ledger differs from registration")
    rows = [json.loads(line) for line in data.splitlines()]
    controls = [row for row in rows if row["condition"] == CONDITION]
    indexed = {row["id"]: row for row in controls}
    if len(controls) != len(indexed):
        raise ValueError("duplicate common-drive parent row")
    return indexed


def perturbations(slot, source):
    rng = FrameRandom(slot["measurement_seed"])
    uniforms = [rng.below(DENOMINATOR) for _ in source]
    for level in LEVELS:
        flips = [value < level for value in uniforms]
        frames = [(x, y, driver ^ flipped) for (x, y, driver), flipped in zip(source, flips)]
        yield level, frames, {"train": sum(flips[:TRAIN - 1]), "test": sum(flips[TRAIN + GUARD:-1])}


def benchmark(level):
    # By bit symmetry the conditional joint distribution given recorded driver
    # zero is the mirror of the distribution given driver one.
    error = Fraction(*GENERATOR["generator"]["flip_probability"])
    noise = Fraction(level, DENOMINATOR)
    bit = (1 - error, error)
    flip = error + (1 - 2 * error) * noise
    marginal = (1 - flip, flip)
    terms = []
    for x, y in product(range(2), repeat=2):
        joint = (1 - noise) * bit[x] * bit[y] + noise * bit[1 - x] * bit[1 - y]
        terms.append(float(joint) * log2(joint / (marginal[x] * marginal[y])))
    return fsum(terms)


def reference(slot, frames, original):
    try:
        trace = encode_world({"id": trace_id(slot, CONDITION)}, frames)
        if digest(trace) != original["trace_sha256"] or original["permutation_seed"] != slot["permutation_seeds"][CONDITION]:
            raise ValueError("exact-driver trace or seed differs from the published parent row")
        train, test = (fold[0] for fold in prepare(frames))
        for key, value in (("base_loss_bits", loss(basetable(train), basetable(test))),
                           ("rich_loss_bits", loss(train, test))):
            if not isclose(original[key], value, rel_tol=0, abs_tol=1e-10):
                raise ValueError("exact-driver fit differs from the published parent row")
        return {key: original[key] for key in ("status", "rank", "ties", "base_loss_bits", "rich_loss_bits",
                                               "gain_bits_per_target", "trace_sha256", "draws_sha256")}
    except (ValueError, KeyError, TypeError) as error:
        return {"status": "unresolved", "reason": str(error)}


def case_id(slot, level):
    return f"{slot['id']}-noise-{level}"


def summarize(worlds):
    summary = {}
    for level in LEVELS:
        key = str(level)
        outcomes = [world["levels"][key] for world in worlds]
        statuses = Counter(outcome["status"] for outcome in outcomes)
        gains = [case["gain_bits_per_target"] for case in outcomes if "gain_bits_per_target" in case]
        paired = [(world["levels"]["0"], world["levels"][key]) for world in worlds]
        changes = [new["gain_bits_per_target"] - zero["gain_bits_per_target"] for zero, new in paired
                   if "gain_bits_per_target" in zero and "gain_bits_per_target" in new]
        summary[key] = {
            "counts": {status: statuses[status] for status in STATUS},
            "conditional_information_bits": benchmark(level),
            "median_gain_bits_per_target": median(gains) if gains else None,
            "median_paired_gain_change": median(changes) if changes else None,
            "paired_rank_transitions": dict(Counter(f"{a['status']}->{b['status']}" for a, b in paired)),
            "scored_pairs": len(changes),
        }
    return summary


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in ("smoke", "stress") or manifest != stress_design(mode):
        raise ValueError("archive differs from the registered stress roster")
    ledger = parent_ledger()
    worlds = []
    for slot in manifest["slots"]:
        source = world_frames(slot, TRAIN + GUARD + TEST)[CONDITION]
        levels = {}
        for level, frames, flips in perturbations(slot, source):
            if level:
                cell = audit_case(output / slot["id"] / str(level), case_id(slot, level), frames)
            else:
                cell = reference(slot, frames, ledger[slot["id"]])
            levels[str(level)] = cell | {"history_driver_flips": flips}
        worlds.append(slot | {"levels": levels})
    return {"manifest": manifest, "worlds": worlds, "by_noise_numerator": summarize(worlds)}


def run(mode, output):
    manifest = stress_design(mode)
    parent_ledger()
    output.mkdir()
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        source = world_frames(slot, TRAIN + GUARD + TEST)[CONDITION]
        for level, frames, _ in perturbations(slot, source):
            if level:
                write_case(output / slot["id"] / str(level), case_id(slot, level), frames,
                           slot["stress_seeds"][str(level)])
    result = audit(output)
    write_json(output / "report.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("plan")
    for mode in ("smoke", "stress"):
        commands.add_parser(mode).add_argument("--out", type=Path, required=True)
    commands.add_parser("audit").add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            result = stress_design("stress")
        elif args.mode == "audit":
            result = audit(args.archive)
        else:
            result = run(args.mode, args.out)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
