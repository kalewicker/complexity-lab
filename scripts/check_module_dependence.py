"""Run and audit the F08 held-out dependence reference on fixed binary modules."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from math import fsum, log2
from pathlib import Path
from statistics import median

from calibrate_motifs import FrameRandom, encode_world, write_json


PROTOCOL_PATH = Path(__file__).resolve().parents[1] / "protocols/E01-F08-passive-dependence.json"
PROTOCOL_BYTES = PROTOCOL_PATH.read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
BUDGETS = PROTOCOL["training_snapshots"]
CONDITIONS = PROTOCOL["generator"]["conditions"]
CUTOFF = Fraction(*PROTOCOL["forecast"]["gain_cutoff_bits_per_target"])
# A trace frame stores the three sites in source, target, driver order.
FEATURES = {"driver_blind_base": (1,), "driver_blind_rich": (1, 0),
            "conditioned_base": (1, 2), "conditioned_rich": (1, 2, 0)}


def digest(data):
    return sha256(data).hexdigest()


def design(mode):
    test_start = max(BUDGETS) + PROTOCOL["guard_snapshots"]
    frame_count = test_start + PROTOCOL["test_snapshots"]
    targets = {"first_zero_based_index": test_start + 1, "count": frame_count - test_start - 1}
    if targets != PROTOCOL["matched_targets"]:
        raise ValueError("test targets differ from registration")
    slots = []
    for index in range(PROTOCOL["rosters"][mode]):
        namespace = f"{PROTOCOL['protocol']}\n{mode}\n{index}\n"
        seeds = {stream: digest((namespace + stream).encode()) for stream in PROTOCOL["generator"]["streams"]}
        slots.append({"id": f"group-{index:03}", "seeds": seeds})
    return {"protocol_sha256": digest(PROTOCOL_BYTES), "mode": mode, "slots": slots,
            "training_snapshots": BUDGETS, "matched_targets": targets, "frame_count": frame_count}


def world_frames(slot, count):
    streams = {name: FrameRandom(seed) for name, seed in slot["seeds"].items()}
    numerator, denominator = PROTOCOL["generator"]["flip_probability"]
    latent = [streams["latent"].below(2) for _ in range(count + 1)]
    parent = latent[1:]
    source = [bit ^ (streams["source_flip"].below(denominator) < numerator) for bit in parent]
    target = [bit ^ (streams["target_flip"].below(denominator) < numerator) for bit in latent[:-1]]
    independent_source = [streams["independent_source"].below(2) for _ in range(count)]
    independent_driver = [streams["independent_driver"].below(2) for _ in range(count)]
    return {
        "independent": list(zip(independent_source, target, independent_driver)),
        "coupled": list(zip(source, target, independent_driver)),
        "common_drive": list(zip(source, target, parent)),
    }


def forecast(training, heldout, features):
    """Estimate a binary distribution from training transitions only."""
    def key(frame):
        return tuple(frame[site] for site in features)

    counts = defaultdict(Counter)
    for past, future in zip(training, training[1:]):
        counts[key(past)][future[1]] += 1

    alpha = float(Fraction(*PROTOCOL["forecast"]["pseudocount_per_target"]))
    losses = []
    unseen = 0
    for past, future in zip(heldout, heldout[1:]):
        row = counts.get(key(past), Counter())
        total = sum(row.values())
        unseen += total == 0
        losses.append(log2((total + 2 * alpha) / (row[future[1]] + alpha)))
    return {"loss_bits": fsum(losses), "unseen_context_targets": unseen, "training_contexts": len(counts)}


def score(frames, budget):
    train_end = max(BUDGETS)
    training = frames[train_end - budget:train_end]
    heldout = frames[train_end + PROTOCOL["guard_snapshots"]:]
    scored = len(heldout) - 1
    models = {name: forecast(training, heldout, features) for name, features in FEATURES.items()}
    gains = {kind: (models[f"{kind}_base"]["loss_bits"] - models[f"{kind}_rich"]["loss_bits"]) / scored
             for kind in ("driver_blind", "conditioned")}
    return {"status": "verified", "scored_targets": scored, "models": models,
            "gain_bits_per_target": gains, "at_cutoff": {kind: gain >= CUTOFF for kind, gain in gains.items()}}


def trace_id(slot, condition):
    return f"{slot['id']}-{condition}"


def audit_world(output, slot, plan):
    outcomes = {}
    for condition, frames in world_frames(slot, plan["frame_count"]).items():
        run_id = trace_id(slot, condition)
        path = output / slot["id"] / f"{condition}.cltr"
        try:
            data = path.read_bytes()
            if data != encode_world({"id": run_id}, frames):
                raise ValueError("trace differs from the registered generator")
            outcomes[condition] = {"trace_sha256": digest(data),
                                   "scales": {str(budget): score(frames, budget) for budget in BUDGETS}}
        except FileNotFoundError:
            outcomes[condition] = {"scales": {str(budget): {"status": "unstarted"} for budget in BUDGETS}}
        except (OSError, ValueError) as error:
            outcomes[condition] = {"scales": {str(budget): {"status": "unresolved", "reason": str(error)}
                                              for budget in BUDGETS}}
    return slot | {"conditions": outcomes}


def summarize(worlds):
    summary = {}
    for budget in map(str, BUDGETS):
        table = {}
        for condition in CONDITIONS:
            scores = [world["conditions"][condition]["scales"][budget] for world in worlds]
            counts = Counter(row["status"] for row in scores)
            verified = [row for row in scores if row["status"] == "verified"]
            table[condition] = {
                "status_counts": {status: counts[status] for status in ("verified", "unresolved", "unstarted")},
                "at_cutoff": {kind: sum(row["at_cutoff"][kind] for row in verified)
                              for kind in ("driver_blind", "conditioned")},
                "median_gain_bits_per_target": {
                    kind: median(row["gain_bits_per_target"][kind] for row in verified) if verified else None
                    for kind in ("driver_blind", "conditioned")
                },
            }
        equal = 0
        for world in worlds:
            coupled, common = (world["conditions"][kind]["scales"][budget] for kind in ("coupled", "common_drive"))
            if coupled["status"] == common["status"] == "verified":
                equal += all(coupled["models"][key] == common["models"][key]
                             for key in ("driver_blind_base", "driver_blind_rich"))
        summary[budget] = {"conditions": table, "paired_equal_driver_blind": equal}
    return summary


def development_checks(summary, planned):
    rules = PROTOCOL["development_checks"]
    checks = {}
    for budget, scale in summary.items():
        conditions = scale["conditions"]
        checks[budget] = {
            "all_worlds_verified": all(row["status_counts"]["verified"] == planned for row in conditions.values()),
            "paired_driver_blind_equivalence": scale["paired_equal_driver_blind"] == planned,
            "conditioned_coupled_detected": conditions["coupled"]["at_cutoff"]["conditioned"] >=
                                            rules["minimum_conditioned_coupled_at_cutoff_per_scale"],
            "conditioned_independent_control": conditions["independent"]["at_cutoff"]["conditioned"] <=
                                               rules["maximum_conditioned_independent_at_cutoff_per_scale"],
            "conditioned_common_drive_control": conditions["common_drive"]["at_cutoff"]["conditioned"] <=
                                                rules["maximum_conditioned_common_drive_at_cutoff_per_scale"],
            "driver_blind_common_drive_detected": conditions["common_drive"]["at_cutoff"]["driver_blind"] >=
                                                  rules["minimum_unconditioned_common_drive_at_cutoff_per_scale"],
        }
    return {"by_scale": checks, "pass": all(all(group.values()) for group in checks.values())}


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in PROTOCOL["rosters"] or manifest != design(mode):
        raise ValueError("archive differs from the registered roster")
    worlds = [audit_world(output, slot, manifest) for slot in manifest["slots"]]
    summary = summarize(worlds)
    result = {"manifest": manifest, "worlds": worlds, "by_scale": summary}
    if mode == "development":
        result["development_checks"] = development_checks(summary, len(worlds))
    return result


def run(mode, output):
    manifest = design(mode)
    output.mkdir()
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        root = output / slot["id"]
        root.mkdir()
        for condition, frames in world_frames(slot, manifest["frame_count"]).items():
            (root / f"{condition}.cltr").write_bytes(encode_world({"id": trace_id(slot, condition)}, frames))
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
