"""Calibrate the entire F09 discovery pipeline against histogram-preserving shuffles."""

import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path

from calibrate_motifs import FrameRandom, rejection_ceiling, upper_bound_millionths, write_json
from check_learned_composition import MAX_RULES, PROTOCOL_BYTES as PARENT_BYTES, SCALES, digest, fixture
from motif_composition import discover


PROTOCOL_PATH = Path(__file__).resolve().parents[1] / "protocols/E01-F09-composition-calibration.json"
PROTOCOL_BYTES = PROTOCOL_PATH.read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
CONDITIONS = PROTOCOL["conditions"]
NULL, PLANT = CONDITIONS
DRAWS = PROTOCOL["permutation"]["draws"]
COPIES = PROTOCOL["copies_per_window"]
DECISION = PROTOCOL["decision"]
CUTOFF = Fraction(*DECISION["rank_cutoff"])
TAIL = Fraction(*DECISION["family_error"]) / len(CONDITIONS)
STATUSES = ("rejected", "retained", "unresolved", "unstarted")


def count_gates(n):
    ceiling = rejection_ceiling(n, Fraction(*DECISION["maximum_false_positive_rate"]), TAIL)
    floor = n - rejection_ceiling(n, 1 - Fraction(*DECISION["minimum_sensitivity"]), TAIL)
    if (ceiling, floor) != (DECISION["maximum_possible_false_positives"], DECISION["minimum_detected_plants"]):
        raise ValueError("registered thresholds disagree with the exact binomial gates")
    return ceiling, floor


def plan(mode):
    if digest(PARENT_BYTES) != PROTOCOL["parent_protocol_sha256"] or COPIES not in SCALES:
        raise ValueError("parent fixture or scale differs from registration")
    if Fraction(1, DRAWS + 1) > CUTOFF:
        raise ValueError("permutation rank cannot reach the registered cutoff")
    count_gates(PROTOCOL["rosters"]["validation"])
    slots = []
    for i in range(PROTOCOL["rosters"][mode]):
        namespace = f"{PROTOCOL['protocol']}\n{mode}\n{i}\n"
        slots.append({"id": f"group-{i:03}", "seed": digest((namespace + "fixture").encode()),
                      "permutation_seeds": {c: digest((namespace + f"permutation.{c}").encode())
                                            for c in CONDITIONS}})
    return {"protocol_sha256": digest(PROTOCOL_BYTES), "mode": mode, "copies": COPIES,
            "max_rules": MAX_RULES, "draws": DRAWS, "conditions": CONDITIONS, "slots": slots}


def permutation_gains(data, seed):
    rng = FrameRandom(seed)
    for _ in range(DRAWS):
        training, heldout = data["training"].copy(), data["heldout"].copy()
        rng.shuffle(training)
        rng.shuffle(heldout)
        yield discover(data | {"training": training, "heldout": heldout}, MAX_RULES)["supported_gain_bits"]


def checked_rank(draws, observed):
    maximum = observed["base_heldout_bits"]
    if len(draws) != DRAWS or any(type(gain) is not int or not 0 <= gain <= maximum for gain in draws):
        raise ValueError("invalid registered permutation gain array")
    gain = observed["supported_gain_bits"]
    extreme = sum(value >= gain for value in draws)
    return [extreme + 1, DRAWS + 1], sum(value == gain for value in draws)


def audit_case(directory, slot, condition):
    if not directory.exists():
        return {"status": "unstarted"}
    try:
        data = (directory / "input.json").read_bytes()
        observed = json.loads(data)
        if observed != fixture(slot, COPIES, condition):
            raise ValueError("input differs from the registered fixture")
        result = discover(observed, MAX_RULES)
        serialized = (directory / "null_gains.json").read_bytes()
        draws = json.loads(serialized)
        rank, ties = checked_rank(draws, result)
        return {
            "status": "rejected" if Fraction(*rank) <= CUTOFF else "retained",
            "rank": rank, "ties": ties, "observed_gain_bits": result["supported_gain_bits"],
            "trained_depth": result["trained_depth"], "supported_depth": result["supported_depth"],
            "input_sha256": digest(data), "null_gains_sha256": digest(serialized),
        }
    except (KeyError, OSError, TypeError, ValueError) as error:
        return {"status": "unresolved", "reason": str(error)}


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in PROTOCOL["rosters"] or manifest != plan(mode):
        raise ValueError("archive differs from the registered roster")
    worlds = [slot | {"conditions": {condition: audit_case(output / slot["id"] / condition, slot, condition)
                                     for condition in CONDITIONS}} for slot in manifest["slots"]]
    strata = {}
    for condition in CONDITIONS:
        cases = [world["conditions"][condition] for world in worlds]
        counts = Counter(case["status"] for case in cases)
        strata[condition] = {status: counts[status] for status in STATUSES}
        strata[condition]["positive_observed_gain"] = sum(case.get("observed_gain_bits", 0) > 0 for case in cases)
    result = {"manifest": manifest, "worlds": worlds, "strata": strata}
    if mode == "validation":
        n = len(worlds)
        ceiling, floor = count_gates(n)
        possible = n - strata[NULL]["retained"]
        detected = strata[PLANT]["rejected"]
        result["decision"] = {
            "possible_false_positives": possible, "detected_plants": detected,
            "false_positive_upper_millionths": upper_bound_millionths(n, possible, TAIL),
            "sensitivity_lower_millionths": 10**6 - upper_bound_millionths(n, n - detected, TAIL),
            "pass": possible <= ceiling and detected >= floor,
        }
    return result


def run(mode, output):
    manifest = plan(mode)
    output.mkdir()
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        for condition in CONDITIONS:
            directory = output / slot["id"] / condition
            directory.mkdir(parents=True)
            data = fixture(slot, COPIES, condition)
            write_json(directory / "input.json", data)
            gains = list(permutation_gains(data, slot["permutation_seeds"][condition]))
            write_json(directory / "null_gains.json", gains)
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
            result = plan("validation")
        elif args.mode == "audit":
            result = audit(args.archive)
        else:
            result = run(args.mode, args.out)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
