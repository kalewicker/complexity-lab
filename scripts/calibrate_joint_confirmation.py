"""Calibrate a two-entry dictionary and role-conditional confirmation on mixed traces."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from fractions import Fraction
import io
import json
from math import perm
from pathlib import Path
import shutil

from calibrate_confirmation import DEPENDENT, plan as confirmation_plan
from calibrate_motifs import (FrameRandom, encode_world, evaluator_receipt, load_protocol,
                              rejection_ceiling, seeded_slot, separated_block_order,
                              upper_bound_millionths, write_json)
from check_extractor_history import PROTOCOL as HISTORY, compact, digest, placements
from motif_history import COVERAGE_INPUT_SCHEMA, MODEL, categorical_definition, replay


PANEL = load_protocol("E01-F10-F18-joint-confirmation.json", "--categorical-motif-dictionary-temporal-evidence")
FAMILIES = PANEL.data["families"]
POPULATION = PANEL.data["population"]
STRATA = POPULATION["strata"]
CHECKPOINTS = PANEL.data["scored_checkpoints"]
DICT_MODEL = "categorical.frozen_two_motif.v1"


def plan():
    if PANEL.data["confirmation_protocol_sha256"] != DEPENDENT.digest:
        raise ValueError("joint calibration pins a different confirmation protocol")
    cutoff = Fraction(confirmation_plan(DEPENDENT)["partial_conjunction_alpha"]) / (
        len(CHECKPOINTS) - HISTORY.data["policy"]["minimum_support_windows"] + 1)
    decision = PANEL.data["decision"]
    size = POPULATION["histories_per_stratum"]
    tail = Fraction(*decision["family_error"]) / len(STRATA)
    ceiling = rejection_ceiling(size, Fraction(*decision["maximum_false_pair_rate"]), tail)
    floor = size - rejection_ceiling(size, 1 - Fraction(*decision["minimum_sensitivity"]), tail)
    return {"protocol": PANEL.data["protocol"], "protocol_sha256": PANEL.digest,
            "histories_per_stratum": size, "folds_per_history": len(CHECKPOINTS), "window_tail_cutoff": str(cutoff),
            "bound_tail_error": str(tail), "maximum_possible_false_pairs": ceiling, "minimum_detected_pairs": floor}


def roster(mode):
    key = "smoke_histories_per_stratum" if mode == "smoke" else "histories_per_stratum"
    return [seeded_slot(PANEL.data["protocol"], mode, name, i)
            for name in STRATA for i in range(POPULATION[key])]


def fixture(mode, history, checkpoint, *, namespace=PANEL.data["protocol"], recipe=None):
    stratum = STRATA[history["stratum"]] if recipe is None else recipe
    slot = seeded_slot(namespace, mode, history["id"], checkpoint)
    shared = stratum["shared"]
    origin = shared[0] if checkpoint in shared else checkpoint
    train, guard, test, sites = PANEL.split
    first, second = FAMILIES.values()
    persistent_count = len(first) + len(second)

    def rng(phase, channel):
        seed = seeded_slot(namespace, mode, f"{history['id']}-{phase}-{channel}", origin)
        return FrameRandom(seed["input_seed"])

    frames = []
    for phase, frames_count in (("train", train + guard), ("test", test)):
        layout = separated_block_order(rng(phase, "sites"), sites, len(first), len(second))
        constant = []
        for role, family in FAMILIES.items():
            order = list(family)
            if checkpoint not in stratum[role]:
                rng(phase, role).shuffle(order)
            constant.extend(order)
        for _ in range(frames_count):
            start = 100 + 1000 * checkpoint + sites * len(frames)
            labels = constant + list(range(start, start + sites - persistent_count))
            frames.append([labels[i] for i in layout])
    return slot, frames


def checked_costs(text, slot):
    row, = csv.DictReader(io.StringIO(text))
    split = ("train_snapshots", "guard_snapshots", "test_snapshots", "sites")
    seen = ("train_seen", "guard_seen", "test_seen")
    train, guard, test, _ = PANEL.split
    stamps = (train - 1, train + guard, train + guard + test - 1)
    if (None in row or None in row.values() or row["run_id"] != slot["id"] or row["code_id"] != DICT_MODEL
            or row["status"] != "valid" or row["encoding"] != "categorical-u32" or row["exact"] != "true"
            or tuple(int(row[key]) for key in split) != PANEL.split
            or tuple(int(row[key]) for key in seen) != PANEL.split[:3]
            or tuple(int(row[f"{key}_sequence"]) for key in ("train_end", "test_start", "test_end")) != stamps):
        raise ValueError("receipt does not resolve the registered mixed split")
    if not row["model_bits"]:
        evidence_fields = [f"{entry}_{field}" for entry in ("first", "second") for field in
                           ("pattern", "test_placements", "occurrences")]
        if row["reason"] != "no_training_dictionary" or any(row[key] for key in evidence_fields):
            raise ValueError("missing dictionary costs disagree with the evidence")
        return row, None
    baseline = int(row["baseline_model_bits"]) + int(row["baseline_test_bits"])
    first = int(row["first_model_bits"]) + int(row["first_test_bits"])
    pair = int(row["model_bits"]) + int(row["test_bits"])
    parts = ("test_header_bits", "placement_bits", "residual_bits")
    if (row["reason"] or int(row["charged_gain_vs_first_bits"]) != first - pair
            or int(row["charged_gain_vs_baseline_bits"]) != baseline - pair
            or int(row["test_bits"]) != sum(int(row[key]) for key in parts)):
        raise ValueError("dictionary costs do not reconcile")
    return row, (baseline - first, first - pair)


def family_evidence(frames, pattern, family, hit):
    ordered = [tuple((i, label) for i, label in enumerate(frame) if label in family) for frame in frames]
    if (sorted(label for _, label in ordered[0]) != sorted(family)
            or any(frame != ordered[0] for frame in ordered)):
        raise ValueError("held-out family histories vary or have duplicate or missing labels")
    occupied = {site for site, _ in ordered[0]}
    starts = sum(all(site + j in occupied for j in range(len(pattern))) for site in occupied)
    # A fixed tuple of distinct labels can occur at only one of these starts in each assignment.
    return Fraction(starts, perm(len(family), len(pattern))) if hit else Fraction(1)


def evidence(row, gains, frames, scope, cutoff, *, families=FAMILIES):
    if gains is None:
        return [], {"evidence": "no_dictionary"}
    train, guard, _, _ = PANEL.split
    test = frames[train + guard:]
    patterns = [[int(label) for label in row[f"{name}_pattern"].split()] for name in ("first", "second")]
    costs = [categorical_definition(pattern)[1] for pattern in patterns]
    if costs[0] != int(row["first_model_bits"]) or sum(costs) != int(row["model_bits"]):
        raise ValueError("reported definitions do not reproduce the model charge")
    occupied = set()
    entries = []
    for kind, pattern, gain in zip(("first", "second"), patterns, gains, strict=True):
        starts = []
        for candidate in placements(test, pattern, nonoverlapping=True):
            frame, site = map(int, candidate.split(":"))
            footprint = {(frame, i) for i in range(site, site + len(pattern))}
            if not footprint & occupied:
                occupied.update(footprint)
                starts.append(candidate)
        if starts != row[f"{kind}_test_placements"].split() or len(starts) != int(row[f"{kind}_occurrences"]):
            raise ValueError("dictionary placements disagree with the held-out frames")
        role = next((name for name, labels in families.items()
                     if set(pattern) <= set(labels) and len(set(pattern)) == len(pattern)), None)
        entries.append({"role": role, "pattern": pattern, "charged_gain_bits": gain, "placements": starts})
    if {item["role"] for item in entries} != families.keys():
        return [], {"evidence": "mixed_nominee", "entries": entries}
    fold = digest(compact(["categorical.mixed_heldout.v1", scope, test]).encode())
    observations = []
    for item in entries:
        matches = len(item["placements"])
        if matches not in (0, len(test)):
            raise ValueError("held-out occurrence varied across a fixed family layout")
        tail = family_evidence(test, item["pattern"], families[item["role"]], matches)
        item["tail"] = str(tail)
        item["supported"] = bool(matches and item["charged_gain_bits"] > 0 and tail <= cutoff)
        if item["supported"]:
            observations.append({"pattern": item["pattern"], "support_id": fold, "occurrence_ids": item["placements"]})
    return observations, {"evidence": "scored_pair", "entries": entries}


def read_score(directory, mode, history, checkpoint, evaluator, namespace):
    slot, frames = fixture(mode, history, checkpoint, namespace=namespace)
    trace = directory / f"{checkpoint:02}.cltr"
    receipt = trace.with_suffix(".json")
    expected = encode_world(slot, frames)
    if evaluator:
        trace.write_bytes(expected)
        command = [str(evaluator), PANEL.command, *map(str, PANEL.split), str(trace)]
        record = evaluator_receipt(command, PANEL.data["execution"]["timeout_seconds_per_fold"])
        write_json(receipt, record | {"trace_sha256": digest(expected)})
    actual = trace.read_bytes()
    scored = json.loads(receipt.read_text(encoding="utf-8"))
    if actual != expected or scored["trace_sha256"] != digest(actual):
        raise ValueError("fixture trace or scorer digest differs")
    if scored["status"] != "exited" or scored["returncode"] != 0:
        raise ValueError("joint dictionary score did not complete")
    parsed, gains = checked_costs(scored["stdout"], slot)
    return parsed, gains, frames


def scored_fold(directory, mode, history, checkpoint, evaluator, cutoff, namespace):
    parsed, gains, frames = read_score(directory, mode, history, checkpoint, evaluator, namespace)
    return evidence(parsed, gains, frames, history["id"], cutoff)


def evaluate(directory, mode, history, evaluator, cutoff, *, namespace=PANEL.data["protocol"]):
    if evaluator:
        directory.mkdir()
    if not directory.exists():
        return {"status": "unstarted", "folds": []}
    header = {"schema": COVERAGE_INPUT_SCHEMA, "scope": history["id"], "model": MODEL, "policy": HISTORY.data["policy"]}
    windows, details, failures = [], [], []
    for checkpoint in CHECKPOINTS:
        try:
            observations, detail = scored_fold(directory, mode, history, checkpoint, evaluator, cutoff, namespace)
        except (KeyError, OSError, TypeError, ValueError) as error:
            observations, detail = [], {"evidence": "unresolved", "reason": str(error)}
            failures.append(checkpoint)
        windows.append({"checkpoint": checkpoint, "motifs": observations, "checked_absent": []})
        details.append({"checkpoint": checkpoint, **detail})
    stream = "".join(compact(record) + "\n" for record in (header, *windows))
    path = directory / "windows.jsonl"
    if evaluator:
        path.write_text(stream, encoding="utf-8")
    elif not path.is_file() or path.read_text(encoding="utf-8") != stream:
        failures.append("history_input")
    result = replay(header, windows)["windows"][-1]
    confirmations = {item["id"]: item["confirmed_at"] for item in result["motifs"] if item["confirmed_at"] is not None}
    roles = {role for role, family in FAMILIES.items() for item in result["motifs"]
             if item["id"] in confirmations and set(item["pattern"]) <= set(family)}
    if failures:
        status = "unresolved"
    elif STRATA[history["stratum"]]["joint_plant"]:
        expected = {categorical_definition(pattern)[0] for pattern in FAMILIES.values()}
        status = "detected" if confirmations.keys() == expected else "missed"
    else:
        status = "false_pair" if roles == FAMILIES.keys() else "clear"
    return {"status": status, "confirmations": confirmations, "roles": sorted(roles), "folds": details,
            "failures": failures}


def summarize(mode, manifest, outcomes):
    design = manifest["design"]
    tail = Fraction(design["bound_tail_error"])
    strata = {}
    for name, spec in STRATA.items():
        rows = [row for row in outcomes if row["stratum"] == name]
        counts = Counter(row["status"] for row in rows)
        result = {"histories": len(rows), "statuses": dict(counts),
                  "singletons": sum(len(row.get("roles", [])) == 1 for row in rows),
                  "fold_evidence": dict(Counter(fold["evidence"] for row in rows for fold in row["folds"]))}
        if mode == "run":
            if spec["joint_plant"]:
                detected = counts["detected"]
                lower = 10**6 - upper_bound_millionths(len(rows), len(rows) - detected, tail)
                result.update(sensitivity_lower_millionths=lower, passed=detected >= design["minimum_detected_pairs"])
            else:
                adverse = counts["false_pair"] + counts["unresolved"] + counts["unstarted"]
                upper = upper_bound_millionths(len(rows), adverse, tail)
                result.update(false_pair_upper_millionths=upper, passed=adverse <= design["maximum_possible_false_pairs"])
        strata[name] = result
    passed = (all(row["status"] not in ("unresolved", "unstarted") for row in outcomes) if mode == "smoke"
              else all(stratum["passed"] for stratum in strata.values()))
    return {"mode": mode, "design": design, "evaluator_sha256": manifest["evaluator_sha256"],
            "histories": len(outcomes), "ledger_sha256": digest(compact(outcomes).encode()),
            "strata": strata, "passed": passed}


def panel(mode, output, source=None):
    design, slots = plan(), roster(mode)
    if source:
        output.mkdir()
    evaluator = (output / "clab-eval").resolve()
    if source:
        shutil.copy2(source, evaluator)
    manifest = {"mode": mode, "design": design, "slots": slots, "evaluator_sha256": digest(evaluator.read_bytes())}
    path = output / "manifest.json"
    if source:
        write_json(path, manifest)
    elif json.loads(path.read_text(encoding="utf-8")) != manifest:
        raise ValueError("archive manifest or evaluator does not match the registration")
    cutoff = Fraction(design["window_tail_cutoff"])

    def visit(slot):
        result = evaluate(output / slot["id"], mode, slot, evaluator if source else None, cutoff)
        return {"id": slot["id"], "stratum": slot["stratum"], **result}

    if source:
        with ThreadPoolExecutor(max_workers=PANEL.data["execution"]["workers"]) as workers:
            outcomes = list(workers.map(visit, slots))
    else:
        outcomes = list(map(visit, slots))
    report = summarize(mode, manifest, outcomes)
    if source:
        write_json(output / "ledger.json", outcomes)
        write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("plan")
    for action in ("smoke", "run", "audit"):
        command = commands.add_parser(action)
        command.add_argument("output", type=Path)
        if action != "audit":
            command.add_argument("--evaluator", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "plan":
            result = plan()
        else:
            mode = args.action
            if mode == "audit":
                mode = json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))["mode"]
                if mode not in ("smoke", "run"):
                    raise ValueError("unrecognized joint confirmation roster")
            result = panel(mode, args.output, getattr(args, "evaluator", None))
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
