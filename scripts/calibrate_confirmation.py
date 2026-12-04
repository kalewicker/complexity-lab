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


BASELINE = load_protocol("E01-F10-F18-confirmation-calibration.json", EXTRACTOR.command, True)
DEPENDENT = load_protocol("E01-F10-F18-dependent-confirmation-calibration.json", EXTRACTOR.command, True)
PROTOCOLS = {"baseline": BASELINE, "dependent": DEPENDENT}


def plant_strata(population):
    if "plant_strata" in population:
        return population["plant_strata"]
    return [population["plant_stratum"]]


def plan(protocol=BASELINE):
    if (protocol.data["extractor_history_sha256"] != HISTORY.digest
            or HISTORY.data["site_calibration_sha256"] != SITE_PROTOCOL.digest):
        raise ValueError("calibration pins a different extractor history or site panel")
    if protocol.data.get("previous_calibration_sha256", BASELINE.digest) != BASELINE.digest:
        raise ValueError("calibration pins a different predecessor")
    population = protocol.data["population"]
    scored = protocol.data["schedule"]["scored_checkpoints"]
    decision = protocol.data["decision"]
    size = population["histories_per_stratum"]
    tail = Fraction(*decision["family_error"]) / len(population["strata"])
    ceiling = rejection_ceiling(size, Fraction(*decision["maximum_false_confirmation_rate"]), tail)
    floor = size - rejection_ceiling(size, 1 - Fraction(*decision["minimum_sensitivity"]), tail)
    design = {
        "protocol": protocol.data["protocol"], "protocol_sha256": protocol.digest,
        "histories_per_stratum": size, "scored_windows_per_history": len(scored),
        "draws_per_window": EXTRACTOR.data["decision"]["draws"], "tail_error_per_bound": str(tail),
        "maximum_possible_false_confirmations": ceiling, "minimum_detected_histories": floor,
        "planning_control_pass_probability": round(float(binomial_cdf(
            size, ceiling, Fraction(*decision["planning_false_confirmation_rate"]))), 8),
        "planning_plant_pass_probability": round(float(binomial_cdf(
            size, size - floor, 1 - Fraction(*decision["planning_sensitivity"]))), 8),
    }
    if "partial_conjunction_alpha" in decision:
        required = HISTORY.data["policy"]["minimum_support_windows"]
        alpha = Fraction(*decision["partial_conjunction_alpha"])
        if not 0 < alpha < 1 or not 1 <= required <= len(scored):
            raise ValueError("invalid partial-conjunction test size or required window count")
        multiplier = len(scored) - required + 1
        cutoff = alpha / multiplier
        maximum_rank_numerator = cutoff * (design["draws_per_window"] + 1)
        if maximum_rank_numerator < 1:
            raise ValueError("partial-conjunction cutoff is below the reachable rank range")
        design.update(required_support_windows=required, partial_conjunction_alpha=str(alpha),
                      window_rank_cutoff=str(cutoff), maximum_rank_numerator=int(maximum_rank_numerator))
    return design


def roster(mode, protocol):
    key = "smoke_histories_per_stratum" if mode == "smoke" else "histories_per_stratum"
    population = protocol.data["population"]
    return [seeded_slot(protocol.data["protocol"], mode, name, i)
            for name in population["strata"] for i in range(population[key])]


def fixture(mode, history, checkpoint, protocol):
    stratum = protocol.data["population"]["strata"][history["stratum"]]
    schedule = protocol.data["schedule"]
    alias = checkpoint == schedule["alias_checkpoint"]
    source = schedule["alias_of"] if alias else checkpoint
    shared = stratum.get("shared_layout_checkpoints", [])
    if stratum.get("share_shuffled_order"):
        shared = schedule["scored_checkpoints"]
    origin = shared[0] if source in shared else source
    slot = seeded_slot(protocol.data["protocol"], mode, history["id"], checkpoint)
    generator = seeded_slot(protocol.data["protocol"], mode, history["id"], origin)
    generator["stratum"] = EXTRACTOR.strata[int(source in stratum["planted_checkpoints"])]
    offset = source * 1000
    start = EXTRACTOR.data["population"]["nuisance_label_start"]
    original = HISTORY.data["pattern"]
    replacement = dict(zip(original, protocol.data.get("target_pattern", original), strict=True))
    frames = [[label + offset if label >= start else replacement[label] for label in row]
              for row in world_frames(generator, EXTRACTOR)]
    if alias:
        train, _, _, sites = EXTRACTOR.split
        frames[train] = list(range(20000, 20000 + sites))
    return slot, frames


def observation(directory, mode, history, checkpoint, evaluator, protocol):
    slot, frames = fixture(mode, history, checkpoint, protocol)
    trace = directory / f"{checkpoint:02}.cltr"
    expected = encode_world(slot, frames)
    if evaluator is not None:
        trace.write_bytes(expected)
    actual = trace.read_bytes()
    if actual != expected:
        raise ValueError("trace differs from the registered fixture")
    if checkpoint == protocol.data["schedule"]["alias_checkpoint"]:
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


def evaluate(directory, mode, history, evaluator, protocol, rank_cutoff):
    if evaluator is not None:
        directory.mkdir()
    if not directory.exists():
        return {"status": "unstarted", "windows": []}
    identifier = history["id"]
    header = {"schema": INPUT_SCHEMA, "scope": identifier, "model": MODEL, "policy": HISTORY.data["policy"]}
    checked, evidence, patterns = {}, [], set()
    failures = []
    train, guard, _, _ = EXTRACTOR.split
    schedule = protocol.data["schedule"]
    alias, original_stamp, gap = (schedule[key] for key in ("alias_checkpoint", "alias_of", "gap_checkpoint"))
    checkpoints = sorted([*schedule["scored_checkpoints"], alias, gap])
    for checkpoint in checkpoints:
        try:
            if checkpoint == gap:
                if any(directory.glob(f"{checkpoint:02}.*")):
                    raise ValueError("observation supplied for the registered gap")
                window = {"checkpoint": checkpoint, "coverage": "unknown", "motifs": []}
                detail = {"evidence": "missing"}
            else:
                slot, frames, receipt = observation(directory, mode, history, checkpoint, evaluator, protocol)
                if checkpoint == alias:
                    _, original = fixture(mode, history, original_stamp, protocol)
                    if (frames[:train] != original[:train] or frames[train + guard:] != original[train + guard:]
                            or frames[train:train + guard] == original[train:train + guard]):
                        raise ValueError("alias differs in scored folds or has an unchanged guard")
                    previous, previous_detail = checked[original_stamp]
                    window = previous | {"checkpoint": checkpoint}
                    detail = previous_detail | {"alias_of": original_stamp}
                else:
                    window, detail = checked_window(checkpoint, identifier, slot, frames, receipt, patterns,
                                                    rank_cutoff=rank_cutoff)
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
    target, _ = categorical_definition(protocol.data.get("target_pattern", HISTORY.data["pattern"]))
    if failures:
        status = "unresolved"
    elif history["stratum"] in plant_strata(protocol.data["population"]):
        status = "detected" if set(confirmations) == {target} else "missed"
    else:
        status = "false_confirmation" if confirmations else "clear"
    return {"status": status, "confirmations": confirmations, "windows": evidence, "failures": failures}


def summarize(mode, manifest, ledger, protocol):
    design = manifest["design"]
    tail = Fraction(design["tail_error_per_bound"])
    target, _ = categorical_definition(HISTORY.data["pattern"])
    strata = {}
    population = protocol.data["population"]
    early_checkpoint = protocol.data["schedule"]["scored_checkpoints"][HISTORY.data["policy"]["minimum_support_windows"] - 1]
    for name in population["strata"]:
        rows = [row for row in ledger if row["stratum"] == name]
        statuses = Counter(row["status"] for row in rows)
        result = {"histories": len(rows), "statuses": dict(statuses),
                  "evidence": dict(Counter(window["evidence"] for row in rows for window in row["windows"]))}
        if name in plant_strata(population):
            late = statuses["detected"]
            early = sum(row["status"] == "detected" and row["confirmations"][target] <= early_checkpoint for row in rows)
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


def panel(mode, output, evaluator=None, protocol=BASELINE):
    slots = roster(mode, protocol)
    design = plan(protocol)
    rank_cutoff = Fraction(design["window_rank_cutoff"]) if "window_rank_cutoff" in design else None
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
                **evaluate(output / slot["id"], mode, slot, evaluator, protocol, rank_cutoff)}

    if evaluator is None:
        ledger = list(map(visit, slots))
    else:
        with ThreadPoolExecutor(max_workers=protocol.data["execution"]["workers"]) as workers:
            ledger = list(workers.map(visit, slots))
    report = summarize(mode, manifest, ledger, protocol)
    if evaluator is not None:
        write_json(output / "ledger.json", ledger)
        write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", choices=PROTOCOLS, help="default to the baseline or the archived protocol")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("plan")
    for action in ("smoke", "run", "audit"):
        command = commands.add_parser(action)
        command.add_argument("output", type=Path)
        if action != "audit":
            command.add_argument("--evaluator", type=Path, required=True)
    args = parser.parse_args()
    try:
        protocol = PROTOCOLS.get(args.protocol, BASELINE)
        if args.action == "plan":
            result = plan(protocol)
        else:
            mode = args.action
            if mode == "audit":
                manifest = json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))
                mode = manifest["mode"]
                if args.protocol is None:
                    protocol = next((candidate for candidate in PROTOCOLS.values()
                                     if candidate.data["protocol"] == manifest["design"]["protocol"]), None)
                    if protocol is None:
                        raise ValueError("unrecognized archived protocol")
            if mode not in ("smoke", "run"):
                raise ValueError("unrecognized archived roster")
            result = panel(mode, args.output, getattr(args, "evaluator", None), protocol)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
