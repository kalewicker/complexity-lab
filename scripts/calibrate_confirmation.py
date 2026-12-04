"""Register, run, and audit the fixed F10/F18 confirmation panel."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import json
from pathlib import Path
import shutil

from calibrate_motifs import (SITE_PROTOCOL, binomial_cdf, encode_world, load_protocol,
                              rejection_ceiling, score_receipt, seeded_slot, upper_bound_millionths,
                              world_frames, write_json)
from check_extractor_history import EXTRACTOR, PROTOCOL as HISTORY, checked_window, compact, digest
from motif_history import INPUT_SCHEMA, MODEL, categorical_definition, replay


PANEL = load_protocol("E01-F10-F18-confirmation-calibration.json", EXTRACTOR.command, True)
POPULATION = PANEL.data["population"]
STRATA = POPULATION["strata"]
PLANT = POPULATION["plant_stratum"]
SCHEDULE = PANEL.data["schedule"]
SCORED = SCHEDULE["scored_checkpoints"]
ALIAS = SCHEDULE["alias_checkpoint"]
ORIGINAL = SCHEDULE["alias_of"]
GAP = SCHEDULE["gap_checkpoint"]


def plan():
    if (PANEL.data["extractor_history_sha256"] != HISTORY.digest
            or HISTORY.data["site_calibration_sha256"] != SITE_PROTOCOL.digest):
        raise ValueError("calibration pins a different extractor history or site panel")
    decision = PANEL.data["decision"]
    size = POPULATION["histories_per_stratum"]
    tail = Fraction(*decision["family_error"]) / len(STRATA)
    ceiling = rejection_ceiling(size, Fraction(*decision["maximum_false_confirmation_rate"]), tail)
    floor = size - rejection_ceiling(size, 1 - Fraction(*decision["minimum_sensitivity"]), tail)
    return {
        "protocol": PANEL.data["protocol"], "protocol_sha256": PANEL.digest,
        "histories_per_stratum": size, "scored_windows_per_history": len(SCORED),
        "draws_per_window": EXTRACTOR.data["decision"]["draws"], "tail_error_per_bound": str(tail),
        "maximum_possible_false_confirmations": ceiling, "minimum_detected_histories": floor,
        "planning_control_pass_probability": round(float(binomial_cdf(
            size, ceiling, Fraction(*decision["planning_false_confirmation_rate"]))), 8),
        "planning_plant_pass_probability": round(float(binomial_cdf(
            size, size - floor, 1 - Fraction(*decision["planning_sensitivity"]))), 8),
    }


def roster(mode):
    key = "smoke_histories_per_stratum" if mode == "smoke" else "histories_per_stratum"
    return [seeded_slot(PANEL.data["protocol"], mode, name, i)
            for name in STRATA for i in range(POPULATION[key])]


def fixture(mode, history, checkpoint):
    stratum = STRATA[history["stratum"]]
    slot = seeded_slot(PANEL.data["protocol"], mode, history["id"], checkpoint)
    origin = ORIGINAL if checkpoint == ALIAS or stratum["share_shuffled_order"] else checkpoint
    generator = seeded_slot(PANEL.data["protocol"], mode, history["id"], origin)
    generator["stratum"] = EXTRACTOR.strata[int(origin in stratum["planted_checkpoints"])]
    offset = (ORIGINAL if checkpoint == ALIAS else checkpoint) * 1000
    start = EXTRACTOR.data["population"]["nuisance_label_start"]
    frames = [[label + offset if label >= start else label for label in row]
              for row in world_frames(generator, EXTRACTOR)]
    if checkpoint == ALIAS:
        train, _, _, sites = EXTRACTOR.split
        frames[train] = list(range(20000, 20000 + sites))
    return slot, frames


def observation(directory, mode, history, checkpoint, evaluator):
    slot, frames = fixture(mode, history, checkpoint)
    trace = directory / f"{checkpoint:02}.cltr"
    expected = encode_world(slot, frames)
    if evaluator is not None:
        trace.write_bytes(expected)
    actual = trace.read_bytes()
    if actual != expected:
        raise ValueError("trace differs from the registered fixture")
    if checkpoint == ALIAS:
        if trace.with_suffix(".json").exists():
            raise ValueError("alias has an independent score receipt")
        return slot, frames, None
    receipt = trace.with_suffix(".json")
    if evaluator is not None:
        write_json(receipt, score_receipt(evaluator, trace, slot, EXTRACTOR) | {"trace_sha256": digest(expected)})
    record = json.loads(receipt.read_text(encoding="utf-8"))
    if record["trace_sha256"] != digest(actual):
        raise ValueError("receipt trace digest differs")
    return slot, frames, record


def evaluate(directory, mode, history, evaluator):
    if evaluator is not None:
        directory.mkdir()
    if not directory.exists():
        return {"status": "unstarted", "windows": []}
    identifier = history["id"]
    header = {"schema": INPUT_SCHEMA, "scope": identifier, "model": MODEL, "policy": HISTORY.data["policy"]}
    checked, evidence, patterns = {}, [], set()
    failures = []
    train, guard, _, _ = EXTRACTOR.split
    checkpoints = sorted([*SCORED, ALIAS, GAP])
    for checkpoint in checkpoints:
        try:
            if checkpoint == GAP:
                if any(directory.glob(f"{checkpoint:02}.*")):
                    raise ValueError("observation supplied for the registered gap")
                window = {"checkpoint": checkpoint, "coverage": "unknown", "motifs": []}
                detail = {"evidence": "missing"}
            else:
                slot, frames, receipt = observation(directory, mode, history, checkpoint, evaluator)
                if checkpoint == ALIAS:
                    _, original = fixture(mode, history, ORIGINAL)
                    if (frames[:train] != original[:train] or frames[train + guard:] != original[train + guard:]
                            or frames[train:train + guard] == original[train:train + guard]):
                        raise ValueError("alias differs in scored folds or has an unchanged guard")
                    previous, previous_detail = checked[ORIGINAL]
                    window = previous | {"checkpoint": checkpoint}
                    detail = previous_detail | {"alias_of": ORIGINAL}
                else:
                    window, detail = checked_window(checkpoint, identifier, slot, frames, receipt, patterns)
                    if detail["evidence"] == "extractor_failure":
                        raise ValueError("extractor did not complete a registered split")
            patterns.update(tuple(item["pattern"]) for item in window["motifs"])
        except (KeyError, OSError, TypeError, ValueError) as error:
            window = {"checkpoint": checkpoint, "coverage": "unknown", "motifs": []}
            detail = {"evidence": "unresolved", "reason": str(error)}
            failures.append(checkpoint)
        checked[checkpoint] = window, detail
        evidence.append({"checkpoint": checkpoint, **detail})

    stream = "".join(compact(value) + "\n" for value in (header, *(window for window, _ in checked.values())))
    stream_path = directory / "windows.jsonl"
    if evaluator is not None:
        stream_path.write_text(stream, encoding="utf-8")
    elif not stream_path.is_file() or stream_path.read_text(encoding="utf-8") != stream:
        failures.append("history_input")
    result = replay(header, [window for window, _ in checked.values()])
    confirmations = {event["id"]: row["checkpoint"] for row in result["windows"]
                     for event in row["events"] if event["kind"] == "confirmed"}
    target, _ = categorical_definition(HISTORY.data["pattern"])
    if failures:
        status = "unresolved"
    elif history["stratum"] == PLANT:
        status = "detected" if set(confirmations) == {target} else "missed"
    else:
        status = "false_confirmation" if confirmations else "clear"
    return {"status": status, "confirmations": confirmations, "windows": evidence, "failures": failures}


def summarize(mode, manifest, ledger):
    design = manifest["design"]
    tail = Fraction(design["tail_error_per_bound"])
    target, _ = categorical_definition(HISTORY.data["pattern"])
    strata = {}
    for name in STRATA:
        rows = [row for row in ledger if row["stratum"] == name]
        statuses = Counter(row["status"] for row in rows)
        result = {"histories": len(rows), "statuses": dict(statuses),
                  "evidence": dict(Counter(window["evidence"] for row in rows for window in row["windows"]))}
        if name == PLANT:
            late = statuses["detected"]
            early = sum(row["status"] == "detected" and row["confirmations"][target] <= SCORED[2] for row in rows)
            result.update(detected_by_third=early, detected_by_fifth=late)
            if mode == "run":
                result.update(sensitivity_lower_millionths=10**6 - upper_bound_millionths(len(rows), len(rows) - late, tail),
                              passed=late >= design["minimum_detected_histories"])
        else:
            possible = sum(statuses[status] for status in ("false_confirmation", "unresolved", "unstarted"))
            result["possible_false_confirmations"] = possible
            if mode == "run":
                result.update(false_confirmation_upper_millionths=upper_bound_millionths(len(rows), possible, tail),
                              passed=possible <= design["maximum_possible_false_confirmations"])
        strata[name] = result
    passed = (all(row["status"] not in ("unresolved", "unstarted") for row in ledger) if mode == "smoke"
              else all(result["passed"] for result in strata.values()))
    return {"mode": mode, "design": design, "evaluator_sha256": manifest["evaluator_sha256"],
            "histories": len(ledger), "ledger_sha256": digest(compact(ledger).encode()),
            "strata": strata, "passed": passed}


def panel(mode, output, evaluator=None):
    slots = roster(mode)
    design = plan()
    if evaluator is not None:
        output.mkdir()
        evaluator = Path(shutil.copy2(evaluator, output / "clab-eval")).resolve()
        write_json(output / "manifest.json", {"mode": mode, "design": design, "slots": slots,
                                             "evaluator_sha256": digest(evaluator.read_bytes())})
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["mode"] != mode or manifest["design"] != design or manifest["slots"] != slots
            or manifest["evaluator_sha256"] != digest((output / "clab-eval").read_bytes())):
        raise ValueError("archive manifest or evaluator differs from the registration")

    def visit(slot):
        return {"id": slot["id"], "stratum": slot["stratum"],
                **evaluate(output / slot["id"], mode, slot, evaluator)}

    if evaluator is None:
        ledger = list(map(visit, slots))
    else:
        with ThreadPoolExecutor(max_workers=PANEL.data["execution"]["workers"]) as workers:
            ledger = list(workers.map(visit, slots))
    report = summarize(mode, manifest, ledger)
    if evaluator is not None:
        write_json(output / "ledger.json", ledger)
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
            mode = (json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))["mode"]
                    if args.action == "audit" else args.action)
            if mode not in ("smoke", "run"):
                raise ValueError("unrecognized archived roster")
            result = panel(mode, args.output, getattr(args, "evaluator", None))
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
