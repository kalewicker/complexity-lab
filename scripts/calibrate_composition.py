"""Calibrate the entire F09 discovery pipeline against histogram-preserving shuffles."""

import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path

from calibrate_motifs import FrameRandom, rejection_ceiling, upper_bound_millionths, write_json
from check_learned_composition import MAX_RULES, PROTOCOL_BYTES as PARENT_BYTES, SCALES, digest, fixture
from motif_composition import CODE, SELECTABLE_CODE, discover


PROTOCOL_DIR = Path(__file__).resolve().parents[1] / "protocols"
PROTOCOLS = {"fixed": "E01-F09-composition-calibration.json",
             "selectable": "E01-F09-selectable-calibration.json"}
PROTOCOL_BYTES = (PROTOCOL_DIR / PROTOCOLS["fixed"]).read_bytes()
STATUSES = ("rejected", "retained", "unresolved", "unstarted")


def count_gates(n, decision, tail):
    ceiling = rejection_ceiling(n, Fraction(*decision["maximum_false_positive_rate"]), tail)
    floor = n - rejection_ceiling(n, 1 - Fraction(*decision["minimum_sensitivity"]), tail)
    if (ceiling, floor) != (decision["maximum_possible_false_positives"], decision["minimum_detected_plants"]):
        raise ValueError("registered thresholds disagree with the exact binomial gates")
    return ceiling, floor


def tail_error(protocol):
    return Fraction(*protocol["decision"]["family_error"]) / len(protocol["conditions"])


def plan(mode, protocol_bytes=PROTOCOL_BYTES):
    protocol = json.loads(protocol_bytes)
    copies = protocol["copies_per_window"]
    draws = protocol["permutation"]["draws"]
    conditions = protocol["conditions"]
    decision = protocol["decision"]
    code = protocol.get("composition_code", CODE)
    if digest(PARENT_BYTES) != protocol["parent_protocol_sha256"] or copies not in SCALES:
        raise ValueError("parent fixture or scale differs from registration")
    if code not in (CODE, SELECTABLE_CODE):
        raise ValueError("unknown registered composition code")
    if code == SELECTABLE_CODE:
        ablation = (PROTOCOL_DIR / "E01-F09-residual-code-ablation.json").read_bytes()
        if digest(ablation) != protocol["residual_ablation_sha256"]:
            raise ValueError("residual ablation differs from registration")
    if Fraction(1, draws + 1) > Fraction(*decision["rank_cutoff"]):
        raise ValueError("permutation rank cannot reach the registered cutoff")
    count_gates(protocol["rosters"]["validation"], decision, tail_error(protocol))
    slots = []
    for i in range(protocol["rosters"][mode]):
        namespace = f"{protocol['protocol']}\n{mode}\n{i}\n"
        slots.append({"id": f"group-{i:03}", "seed": digest((namespace + "fixture").encode()),
                      "permutation_seeds": {c: digest((namespace + f"permutation.{c}").encode())
                                            for c in conditions}})
    result = {"protocol_sha256": digest(protocol_bytes), "mode": mode, "copies": copies,
              "max_rules": MAX_RULES, "draws": draws, "conditions": conditions, "slots": slots}
    if "composition_code" in protocol:
        result["composition_code"] = code
    return result


def permutation_gains(data, seed, manifest):
    rng = FrameRandom(seed)
    selectable = manifest.get("composition_code") == SELECTABLE_CODE
    for _ in range(manifest["draws"]):
        training, heldout = data["training"].copy(), data["heldout"].copy()
        rng.shuffle(training)
        rng.shuffle(heldout)
        yield discover(data | {"training": training, "heldout": heldout}, manifest["max_rules"],
                       selectable=selectable)["supported_gain_bits"]


def checked_rank(draws, observed, expected_draws):
    maximum = observed["base_heldout_bits"]
    if (not isinstance(draws, list) or len(draws) != expected_draws
            or any(type(gain) is not int or not 0 <= gain <= maximum for gain in draws)):
        raise ValueError("invalid registered permutation gain array")
    gain = observed["supported_gain_bits"]
    extreme = sum(value >= gain for value in draws)
    return [extreme + 1, expected_draws + 1], sum(value == gain for value in draws)


def audit_case(directory, slot, condition, manifest, cutoff):
    if not directory.exists():
        return {"status": "unstarted"}
    try:
        data = (directory / "input.json").read_bytes()
        observed = json.loads(data)
        if observed != fixture(slot, manifest["copies"], condition):
            raise ValueError("input differs from the registered fixture")
        result = discover(observed, manifest["max_rules"],
                          selectable=manifest.get("composition_code") == SELECTABLE_CODE)
        serialized = (directory / "null_gains.json").read_bytes()
        draws = json.loads(serialized)
        rank, ties = checked_rank(draws, result, manifest["draws"])
        return {
            "status": "rejected" if Fraction(*rank) <= cutoff else "retained",
            "rank": rank, "ties": ties, "observed_gain_bits": result["supported_gain_bits"],
            "trained_depth": result["trained_depth"], "supported_depth": result["supported_depth"],
            "input_sha256": digest(data), "null_gains_sha256": digest(serialized),
        }
    except (KeyError, OSError, TypeError, ValueError) as error:
        return {"status": "unresolved", "reason": str(error)}


def audit(output, protocol_bytes=PROTOCOL_BYTES):
    protocol = json.loads(protocol_bytes)
    cutoff = Fraction(*protocol["decision"]["rank_cutoff"])
    conditions = protocol["conditions"]
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in protocol["rosters"] or manifest != plan(mode, protocol_bytes):
        raise ValueError("archive differs from the registered roster")
    worlds = [slot | {"conditions": {
        condition: audit_case(output / slot["id"] / condition, slot, condition, manifest, cutoff)
        for condition in conditions}} for slot in manifest["slots"]]
    strata = {}
    for condition in conditions:
        cases = [world["conditions"][condition] for world in worlds]
        counts = Counter(case["status"] for case in cases)
        strata[condition] = {status: counts[status] for status in STATUSES}
        strata[condition]["positive_observed_gain"] = sum(case.get("observed_gain_bits", 0) > 0 for case in cases)
    result = {"manifest": manifest, "worlds": worlds, "strata": strata}
    if mode == "validation":
        n = len(worlds)
        tail = tail_error(protocol)
        ceiling, floor = count_gates(n, protocol["decision"], tail)
        null, plant = conditions
        possible = n - strata[null]["retained"]
        detected = strata[plant]["rejected"]
        result["decision"] = {
            "possible_false_positives": possible, "detected_plants": detected,
            "false_positive_upper_millionths": upper_bound_millionths(n, possible, tail),
            "sensitivity_lower_millionths": 10**6 - upper_bound_millionths(n, n - detected, tail),
            "pass": possible <= ceiling and detected >= floor,
        }
    return result


def run(mode, output, protocol_bytes=PROTOCOL_BYTES):
    manifest = plan(mode, protocol_bytes)
    output.mkdir()
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        for condition in manifest["conditions"]:
            directory = output / slot["id"] / condition
            directory.mkdir(parents=True)
            data = fixture(slot, manifest["copies"], condition)
            write_json(directory / "input.json", data)
            gains = list(permutation_gains(data, slot["permutation_seeds"][condition], manifest))
            write_json(directory / "null_gains.json", gains)
    report = audit(output, protocol_bytes)
    write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code", choices=tuple(PROTOCOLS), default="fixed")
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("plan")
    for mode in ("smoke", "validation"):
        commands.add_parser(mode).add_argument("--out", type=Path, required=True)
    commands.add_parser("audit").add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        protocol_bytes = (PROTOCOL_DIR / PROTOCOLS[args.code]).read_bytes()
        if args.mode == "plan":
            result = plan("validation", protocol_bytes)
        elif args.mode == "audit":
            result = audit(args.archive, protocol_bytes)
        else:
            result = run(args.mode, args.out, protocol_bytes)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
