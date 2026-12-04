"""Compare supplied and training-inferred families on the same mixed traces."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from itertools import groupby
import json
from pathlib import Path
import shutil

import calibrate_joint_confirmation as joint
from calibrate_motifs import load_protocol, rejection_ceiling, seeded_slot, upper_bound_millionths, write_json
from check_extractor_history import compact, digest
from motif_history import COVERAGE_INPUT_SCHEMA, MODEL, categorical_definition, replay


PANEL = load_protocol("E01-F10-F18-learned-families.json", joint.PANEL.command)
DECISION = PANEL.data["decision"]
POPULATION = PANEL.data["population"]
STRATA = POPULATION["strata"]
ARMS = ("supplied", "learned")
CUTOFF = Fraction(*DECISION["window_tail_cutoff"])


def plan():
    if (PANEL.data["parent_protocol_sha256"] != joint.PANEL.digest or set(STRATA) != joint.STRATA.keys()
            or CUTOFF != Fraction(joint.plan()["window_tail_cutoff"])):
        raise ValueError("paired calibration does not match the parent protocol")
    size = POPULATION["histories_per_stratum"]
    tail = Fraction(*DECISION["simultaneous_error"]) / (len(ARMS) * len(STRATA))
    return {
        "protocol": PANEL.data["protocol"], "protocol_sha256": PANEL.digest,
        "histories_per_stratum": size, "reserved_scores": size * len(STRATA) * len(joint.CHECKPOINTS),
        "tail_error_per_bound": str(tail), "window_tail_cutoff": str(CUTOFF),
        "maximum_possible_false_pairs": rejection_ceiling(size, Fraction(*DECISION["maximum_false_pair_rate"]), tail),
        "minimum_detected_pairs": size - rejection_ceiling(size, 1 - Fraction(*DECISION["minimum_sensitivity"]), tail),
    }


def infer(training):
    persistent = set.intersection(*(set(frame) for frame in training))
    partitions = []
    for frame in training:
        if sum(label in persistent for label in frame) != len(persistent):
            return {}
        partitions.append([
            tuple(run) for within, run in groupby(frame, key=persistent.__contains__) if within
        ])
    first = partitions[0]
    signature = {frozenset(run) for run in first}
    if (sorted(map(len, first)) != [6, 6]
            or any({frozenset(run) for run in partition} != signature for partition in partitions)):
        return {}
    return dict(zip(("left", "right"), first, strict=True))


def heldout_layout(test, families):
    layouts = []
    for frame in test:
        runs = []
        for family in families.values():
            sites = tuple(i for i, label in enumerate(frame) if label in family)
            if len(sites) != len(family) or {frame[i] for i in sites} != set(family):
                return False
            if sites != tuple(range(sites[0], sites[0] + len(family))):
                return False
            runs.append(sites)
        left, right = sorted(runs)
        if left[-1] + 1 >= right[0]:
            return False
        layouts.append(runs)
    return all(layout == layouts[0] for layout in layouts)


def compare(row, gains, frames, scope):
    train, guard, _, _ = joint.PANEL.split
    test = frames[train + guard:]
    supplied, _ = joint.evidence(row, gains, frames, scope, CUTOFF)
    learned = infer(frames[:train])
    if not learned:
        return supplied, [], {"layout": "training_unresolved", "fault": "unstarted", "correct_groups": False}
    left, right = learned.values()
    fault = {"left": (right[0], *left[1:]), "right": (left[0], *right[1:])}
    correct = {frozenset(group) for group in learned.values()} == {
        frozenset(group) for group in joint.FAMILIES.values()
    }
    valid = heldout_layout(test, learned)
    fault_passed = heldout_layout(test, fault)
    learned_observations = joint.evidence(row, gains, frames, scope, CUTOFF, families=learned)[0] if valid else []
    return supplied, learned_observations, {
        "layout": "accepted" if valid else "rejected",
        "fault": "accepted" if fault_passed else "rejected", "correct_groups": correct,
        "matched_support": supplied == learned_observations,
    }


def evaluate(directory, mode, slot, evaluator):
    if evaluator:
        directory.mkdir()
    windows = {arm: [] for arm in ARMS}
    folds = []
    for checkpoint in joint.CHECKPOINTS:
        try:
            read = joint.read_score(directory, mode, slot, checkpoint, evaluator, PANEL.data["protocol"])
            supplied, learned, detail = compare(*read, slot["id"])
        except (KeyError, OSError, TypeError, ValueError) as error:
            supplied, learned = [], []
            detail = {"layout": "unresolved", "fault": "unstarted", "reason": str(error)}
        folds.append({"checkpoint": checkpoint, **detail})
        for arm, motifs in zip(ARMS, (supplied, learned), strict=True):
            windows[arm].append({"checkpoint": checkpoint, "motifs": motifs, "checked_absent": []})
    header = {"schema": COVERAGE_INPUT_SCHEMA, "scope": slot["id"], "model": MODEL,
              "policy": joint.HISTORY.data["policy"]}
    results = {}
    for arm in ARMS:
        motifs = replay(header, windows[arm])["windows"][-1]["motifs"]
        confirmations = {item["id"]: item["confirmed_at"] for item in motifs if item["confirmed_at"] is not None}
        expected = {categorical_definition(pattern)[0] for pattern in joint.FAMILIES.values()}
        roles = {role for role, family in joint.FAMILIES.items() for item in motifs
                 if item["id"] in confirmations and set(item["pattern"]) <= set(family)}
        if any(fold["layout"] == "unresolved" for fold in folds):
            status = "unresolved"
        elif joint.STRATA[slot["stratum"]]["joint_plant"]:
            status = "detected" if confirmations.keys() == expected else "missed"
        else:
            status = "false_pair" if roles == joint.FAMILIES.keys() else "clear"
        results[arm] = {"status": status, "confirmations": confirmations}
    paired = results["supplied"]["confirmations"] == results["learned"]["confirmations"] and all(
        fold.get("matched_support") and fold["layout"] == "accepted"
        and fold["fault"] == "rejected" and fold["correct_groups"] for fold in folds
    )
    return {"id": slot["id"], "stratum": slot["stratum"], "paired": paired, "arms": results, "folds": folds}


def summarize(mode, manifest, rows):
    design = manifest["design"]
    strata = {}
    for name in STRATA:
        selected = [row for row in rows if row["stratum"] == name]
        n = len(selected)
        paired = sum(row["paired"] for row in selected)
        folded = Counter(fold["fault"] for row in selected for fold in row["folds"])
        arms = {}
        for arm in ARMS:
            counts = Counter(row["arms"][arm]["status"] for row in selected)
            gate = {"statuses": dict(counts)}
            if mode == "run":
                tail = Fraction(design["tail_error_per_bound"])
                if joint.STRATA[name]["joint_plant"]:
                    gate["sensitivity_lower_millionths"] = 10**6 - upper_bound_millionths(n, n - counts["detected"], tail)
                    gate["passed"] = counts["detected"] >= design["minimum_detected_pairs"]
                else:
                    adverse = counts["false_pair"] + counts["unresolved"]
                    gate["false_pair_upper_millionths"] = upper_bound_millionths(n, adverse, tail)
                    gate["passed"] = adverse <= design["maximum_possible_false_pairs"]
            arms[arm] = gate
        strata[name] = {"histories": n, "matched_histories": paired, "injected_faults": dict(folded),
                        "arms": arms, "passed": paired == n and all(gate.get("passed", True) for gate in arms.values())}
    return {"mode": mode, "design": design, "evaluator_sha256": manifest["evaluator_sha256"],
            "histories": len(rows), "ledger_sha256": digest(compact(rows).encode()),
            "strata": strata, "passed": all(stratum["passed"] for stratum in strata.values())}


def panel(mode, directory, source):
    key = "smoke_histories_per_stratum" if mode == "smoke" else "histories_per_stratum"
    slots = [seeded_slot(PANEL.data["protocol"], mode, name, i)
             for name in STRATA for i in range(POPULATION[key])]
    evaluator = (directory / "clab-eval").resolve()
    if source:
        directory.mkdir()
        shutil.copy2(source, evaluator)
    manifest = {"mode": mode, "design": plan(), "slots": slots, "evaluator_sha256": digest(evaluator.read_bytes())}
    manifest_path = directory / "manifest.json"
    if source:
        write_json(manifest_path, manifest)
    elif json.loads(manifest_path.read_text()) != manifest:
        raise ValueError("manifest or evaluator differs from registration")

    def visit(slot):
        return evaluate(directory / slot["id"], mode, slot, evaluator if source else None)

    if source:
        with ThreadPoolExecutor(max_workers=PANEL.data["execution"]["workers"]) as workers:
            rows = list(workers.map(visit, slots))
    else:
        rows = list(map(visit, slots))
    report = summarize(mode, manifest, rows)
    if source:
        write_json(directory / "ledger.json", rows)
        write_json(directory / "report.json", report)
    elif json.loads((directory / "ledger.json").read_text()) != rows or json.loads((directory / "report.json").read_text()) != report:
        raise ValueError("read-only reconstruction differs from archived results")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    subparsers.add_parser("plan")
    for action in ("smoke", "run", "audit"):
        command = subparsers.add_parser(action)
        command.add_argument("directory", type=Path)
        if action != "audit":
            command.add_argument("--evaluator", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "plan":
            report = plan()
        else:
            mode = args.action
            if mode == "audit":
                mode = json.loads((args.directory / "manifest.json").read_text())["mode"]
                if mode not in ("smoke", "run"):
                    raise ValueError("unexpected archive mode")
            report = panel(mode, args.directory, getattr(args, "evaluator", None))
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
