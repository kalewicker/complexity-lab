"""Calibrate the F08 reference with driver-conditional source permutations."""

import argparse
from collections import Counter
from fractions import Fraction
from math import fsum, log2
from pathlib import Path
import json
import struct

from calibrate_motifs import FrameRandom, encode_world, rejection_ceiling, upper_bound_millionths, write_json
from check_module_dependence import PROTOCOL as PARENT, PROTOCOL_BYTES as PARENT_BYTES
from check_module_dependence import digest, trace_id, world_frames


PROTOCOL_PATH = Path(__file__).resolve().parents[1] / "protocols/E01-F08-dependence-calibration.json"
PROTOCOL_BYTES = PROTOCOL_PATH.read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
TRAIN, GUARD, TEST = (PROTOCOL["split"][key] for key in ("train", "guard", "test"))
NULLS = ("independent", "common_drive")
PLANT = "coupled"
CONDITIONS = (*NULLS, PLANT)
RULES = PROTOCOL["decision"]
RANK_CUTOFF = Fraction(*RULES["rank_cutoff"])
TAIL_ERROR = Fraction(*RULES["family_error"]) / len(CONDITIONS)
DRAWS = PROTOCOL["permutation"]["draws"]
DRAW = struct.Struct("<32H")
STATUS = ("rejected", "retained", "unresolved", "unstarted")


def design(mode):
    if (digest(PARENT_BYTES) != PROTOCOL["parent_protocol_sha256"]
            or PARENT["forecast"]["pseudocount_per_target"] != [1, 2]
            or TRAIN not in PARENT["training_snapshots"]):
        raise ValueError("parent F08 forecast or training budget differs from registration")
    targets = {"first_zero_based_index": TRAIN + GUARD + 1, "count": TEST - 1}
    if targets != PROTOCOL["matched_targets"] or Fraction(1, DRAWS + 1) > RANK_CUTOFF:
        raise ValueError("targets or permutation resolution differ from registration")
    slots = []
    for index in range(PROTOCOL["rosters"][mode]):
        namespace = f"{PROTOCOL['protocol']}\n{mode}\n{index}\n"
        seeds = {name: digest((namespace + name).encode()) for name in PARENT["generator"]["streams"]}
        permutations = {name: digest((namespace + "permutation." + name).encode()) for name in CONDITIONS}
        slots.append({"id": f"group-{index:03}", "seeds": seeds, "permutation_seeds": permutations})
    return {"protocol_sha256": digest(PROTOCOL_BYTES), "mode": mode, "slots": slots,
            "split": PROTOCOL["split"], "matched_targets": targets, "draws": DRAWS}


def fold(frames):
    """Count by driver, current target, source, and next target."""
    observed = [0] * 16
    events = [[], []]
    ones = [0, 0]
    for (source, current, driver), future in zip(frames, frames[1:]):
        base = 8 * driver + 4 * current + future[1]
        observed[base + 2 * source] += 1
        events[driver].append(base)
        ones[driver] += source
    groups = []
    majority_table = [0] * 16
    for pool, count in zip(events, ones):
        majority = int(2 * count > len(pool))
        minority = 1 - majority
        for index in pool:
            majority_table[index + 2 * majority] += 1
        groups.append((pool, minority, min(count, len(pool) - count)))
    return observed, majority_table, groups


def draw_table(prepared, rng):
    _, majority, groups = prepared
    counts = majority.copy()
    for event_ids, minority, count in groups:
        pool = event_ids.copy()
        for end in range(len(pool) - 1, len(pool) - count - 1, -1):
            index = rng.below(end + 1)
            event = pool[index]
            pool[index] = pool[end]
            counts[event + 2 * minority] += 1
            counts[event + 2 * (1 - minority)] -= 1
    return counts


def prepare(frames):
    return fold(frames[:TRAIN]), fold(frames[TRAIN + GUARD:])


def basetable(table):
    return tuple(table[i] + table[i + 2] for i in range(16) if i % 4 < 2)


def margins(table):
    ones = tuple(sum(table[i] for i in range(start, start + 8) if i % 4 >= 2) for start in (0, 8))
    return basetable(table), ones


def loss(train, test):
    return fsum(count * log2(2 * (train[i & ~1] + train[i | 1]) + 2) - count * log2(2 * train[i] + 1)
                for i, count in enumerate(test) if count)


def likelihood(train, test):
    """Return the exact unfactored numerator and denominator of the held-out likelihood."""
    numerator = denominator = 1
    for i in range(0, len(train), 2):
        count0, count1 = test[i:i + 2]
        if count0 or count1:
            numerator *= (2 * train[i] + 1) ** count0 * (2 * train[i + 1] + 1) ** count1
            denominator *= (2 * (train[i] + train[i + 1]) + 2) ** (count0 + count1)
    return numerator, denominator


def rank_case(draws, train, test):
    if len(draws) != DRAWS * DRAW.size:
        raise ValueError("archive does not contain all registered draws")
    train_margins, test_margins = margins(train), margins(test)
    obs_num, obs_den = likelihood(train, test)
    extreme = ties = 0
    for record in DRAW.iter_unpack(draws):
        shuffled_train, shuffled_test = record[:16], record[16:]
        if margins(shuffled_train) != train_margins or margins(shuffled_test) != test_margins:
            raise ValueError("surrogate changed a fold or driver margin")
        numerator, denominator = likelihood(shuffled_train, shuffled_test)
        a, b = numerator * obs_den, obs_num * denominator
        extreme += a >= b
        ties += a == b
    rank = [extreme + 1, DRAWS + 1]
    base_loss = loss(basetable(train), basetable(test))
    rich_loss = loss(train, test)
    return {"status": "rejected" if Fraction(*rank) <= RANK_CUTOFF else "retained", "rank": rank,
            "ties": ties, "base_loss_bits": base_loss, "rich_loss_bits": rich_loss,
            "gain_bits_per_target": (base_loss - rich_loss) / sum(test)}


def audit_case(path, run_id, frames):
    if not path.exists():
        return {"status": "unstarted"}
    try:
        trace = (path / "trace.cltr").read_bytes()
        if trace != encode_world({"id": run_id}, frames):
            raise ValueError("trace differs from the registered generator")
        draws = (path / "draws.bin").read_bytes()
        train, test = prepare(frames)
        return rank_case(draws, train[0], test[0]) | {
            "trace_sha256": digest(trace), "draws_sha256": digest(draws),
        }
    except (OSError, ValueError) as error:
        return {"status": "unresolved", "reason": str(error)}


def bounds(counts, size):
    ceiling = rejection_ceiling(size, Fraction(*RULES["maximum_false_positive_rate"]), TAIL_ERROR)
    floor = size - rejection_ceiling(size, 1 - Fraction(*RULES["minimum_sensitivity"]), TAIL_ERROR)
    if (ceiling, floor) != (RULES["maximum_possible_false_positives_per_null"], RULES["minimum_detected_plants"]):
        raise ValueError("registered count gates disagree with exact bounds")
    possible = {name: size - counts[name]["retained"] for name in NULLS}
    detected = counts[PLANT]["rejected"]
    return {
        "possible_false_positives": possible, "detected_plants": detected,
        "false_positive_upper_millionths": {name: upper_bound_millionths(size, total, TAIL_ERROR)
                                            for name, total in possible.items()},
        "sensitivity_lower_millionths": 10**6 - upper_bound_millionths(size, size - detected, TAIL_ERROR),
        "pass": all(total <= ceiling for total in possible.values()) and detected >= floor,
    }


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in PROTOCOL["rosters"] or manifest != design(mode):
        raise ValueError("archive differs from the registered roster")
    worlds = []
    for slot in manifest["slots"]:
        frames = world_frames(slot, TRAIN + GUARD + TEST)
        cases = {name: audit_case(output / slot["id"] / name, trace_id(slot, name), frames[name])
                 for name in CONDITIONS}
        worlds.append(slot | {"conditions": cases})
    totals = {}
    for condition in CONDITIONS:
        counts = Counter(world["conditions"][condition]["status"] for world in worlds)
        totals[condition] = {status: counts[status] for status in STATUS}
    result = {"manifest": manifest, "worlds": worlds, "strata": totals}
    if mode == "validation":
        result["decision"] = bounds(totals, len(worlds))
    return result


def write_case(directory, run_id, frames, seed):
    directory.mkdir(parents=True)
    data = encode_world({"id": run_id}, frames)
    (directory / "trace.cltr").write_bytes(data)
    rng = FrameRandom(seed)
    train, test = prepare(frames)
    draws = b"".join(DRAW.pack(*draw_table(train, rng), *draw_table(test, rng)) for _ in range(DRAWS))
    (directory / "draws.bin").write_bytes(draws)


def run(mode, output):
    manifest = design(mode)
    output.mkdir()
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        frames = world_frames(slot, TRAIN + GUARD + TEST)
        for condition in CONDITIONS:
            write_case(output / slot["id"] / condition, trace_id(slot, condition), frames[condition],
                       slot["permutation_seeds"][condition])
    result = audit(output)
    write_json(output / "report.json", result)
    return result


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
            result = design("validation")
            result["count_gates"] = {
                "maximum_possible_false_positives_per_null": RULES["maximum_possible_false_positives_per_null"],
                "minimum_detected_plants": RULES["minimum_detected_plants"],
            }
        elif args.mode == "audit":
            result = audit(args.archive)
        else:
            result = run(args.mode, args.out)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
