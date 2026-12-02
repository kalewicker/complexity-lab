"""Run and audit the registered context-state threshold selection and validation."""

import argparse
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from math import isclose, log2
from pathlib import Path
import shutil
import struct
import subprocess

from calibrate_motifs import FrameRandom, rejection_ceiling, upper_bound_millionths, write_json
from cltr_fixture import META, chunk, header


PROTOCOL_BYTES = (Path(__file__).resolve().parents[1] /
                  "protocols/E01-T09-context-state-calibration.json").read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
WINDOW = PROTOCOL["window"]
DECISION = PROTOCOL["decision"]
POPULATION = PROTOCOL["population"]
STRATA = POPULATION["strata"]
THRESHOLDS = PROTOCOL["threshold_millibits"]
ARGUMENTS = tuple(WINDOW[key] for key in ("train", "guard", "test", "site", "alphabet", "depth", "horizon"))


def roster(mode):
    for stratum in STRATA:
        for i in range(POPULATION[f"{mode}_per_stratum"]):
            namespace = f"{PROTOCOL['protocol']}\n{mode}\n{stratum}\n{i}\n"
            yield {"id": f"{stratum}-{i:03}", "stratum": stratum, "seed": sha256(namespace.encode()).hexdigest()}


def world_trace(slot):
    rng = FrameRandom(slot["seed"])
    state = rng.below(2)
    size = WINDOW["train"] + WINDOW["guard"] + WINDOW["test"]
    data = bytearray(header(META | {"run_id": slot["id"]}))
    for i in range(size):
        if i:
            state = rng.below(2) if slot["stratum"] == STRATA[0] else state ^ (rng.below(8) == 0)
        data.extend(chunk(1, i, i, i, struct.pack("<I", state)))
    data.extend(chunk(0, size, size - 1, size - 1))
    return data


def checked_state_row(report, slot, threshold, protocol=PROTOCOL):
    if report["exit"] != 0:
        raise ValueError(report.get("error") or report.get("stderr", "").strip() or "evaluator failed")
    row, = csv.DictReader(io.StringIO(report["stdout"]))
    if (None in row or None in row.values() or row["status"] != "valid" or row["reason"]
            or row["run_id"] != slot["id"] or row["code_id"] != protocol["scorer"]):
        raise ValueError("unexpected scorer status or identity")
    window = protocol["window"]
    args = tuple(window[key] for key in ("train", "guard", "test", "site", "alphabet", "depth", "horizon"))
    expected = dict(zip(("train_seen", "guard_seen", "test_seen", "site", "alphabet_size",
                         "maximum_depth", "horizon", "state_js_millibits"), (*args, threshold)))
    test_start = window["train"] + window["guard"]
    for anchor, stamp in (("train_end", window["train"] - 1), ("test_start", test_start),
                          ("test_end", test_start + window["test"] - 1)):
        expected.update({f"{anchor}_{key}": stamp for key in ("sequence", "time", "work")})
    if any(int(row[key]) != value for key, value in expected.items()):
        raise ValueError("scorer arguments or realized windows differ from registration")
    scored, known, unknown, supported, trained = (
        int(row[key]) for key in ("scored_symbols", "known_targets", "unknown_targets",
                                  "supported_contexts", "trained_states")
    )
    counts = list(map(int, row["state_target_counts"].split()))
    depths = list(map(int, row["context_depth_counts"].split()))
    if (scored != window["test"] - 7 - window["horizon"] or len(counts) != trained or not 0 <= trained <= supported
            or sum(counts) != known or known + unknown != scored or unknown < 0 or any(count < 0 for count in counts)
            or len(depths) != 9 or depths[0] != unknown or sum(depths) != scored
            or any(depths[window["depth"] + 1:]) or any(count < 0 for count in depths)
            or not isclose(float(row["unknown_fraction"]), unknown / scored, rel_tol=0, abs_tol=1e-14)):
        raise ValueError("inconsistent state counts or coverage")
    if known:
        entropy = -sum((count / known) * log2(count / known) for count in counts if count)
        if not isclose(float(row["known_state_entropy_bits"]), entropy, rel_tol=0, abs_tol=1e-12):
            raise ValueError("entropy disagrees with occupied-state counts")
    elif row["known_state_entropy_bits"]:
        raise ValueError("entropy should be absent without known assignments")
    return row, counts


def case_decision(report, slot, threshold):
    row, counts = checked_state_row(report, slot, threshold)
    scored, known, unknown, trained = (int(row[key]) for key in
        ("scored_symbols", "known_targets", "unknown_targets", "trained_states"))
    occupied = [count for count in counts if count]
    enough_coverage = Fraction(unknown, scored) <= Fraction(*DECISION["maximum_unknown_fraction"])
    if slot["stratum"] == STRATA[0]:
        passed = enough_coverage and len(occupied) == 1
    else:
        passed = (enough_coverage and len(occupied) == 2
                  and Fraction(min(occupied), known) >= Fraction(*DECISION["minimum_sticky_state_share_of_known"]))
    return {"status": "pass" if passed else "fail", "occupied_states": len(occupied),
            "trained_states": trained, "known_targets": known, "unknown_targets": unknown, "state_counts": counts}


def audit_world(directory, slot, thresholds):
    if not directory.exists():
        return {str(t): {"status": "unstarted"} for t in thresholds}
    try:
        receipt = json.loads((directory / "receipt.json").read_bytes())
        trace = (directory / "trace.cltr").read_bytes()
        if sha256(trace).hexdigest() != receipt["trace_sha256"] or trace != world_trace(slot):
            raise ValueError("trace differs from registered generator")
        reports = receipt["reports"]
    except (OSError, KeyError, TypeError, ValueError) as error:
        return {str(t): {"status": "unresolved", "reason": str(error)} for t in thresholds}
    results = {}
    for t in thresholds:
        try:
            results[str(t)] = case_decision(reports[str(t)], slot, t)
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
            results[str(t)] = {"status": "unresolved", "reason": str(error)}
    return results


def validation_counts():
    n = POPULATION["validation_per_stratum"]
    tail = Fraction(*DECISION["family_error"]) / 2
    iid = n - rejection_ceiling(n, Fraction(*DECISION["maximum_iid_failure_rate"]), tail)
    sticky = n - rejection_ceiling(n, 1 - Fraction(*DECISION["minimum_sticky_success_rate"]), tail)
    if (iid, sticky) != (DECISION["minimum_required_validation_iid_passes"],
                         DECISION["minimum_required_validation_sticky_passes"]):
        raise ValueError("registered count gates disagree with exact bounds")
    return n, tail, iid, sticky


def audit(archive, selection=None):
    manifest = json.loads((archive / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in ("smoke", "development", "validation"):
        raise ValueError("invalid archive mode")
    thresholds = [selection["threshold"]] if mode == "validation" and selection else THRESHOLDS
    expected = build_manifest(mode, sha256((archive / "clab-eval").read_bytes()).hexdigest(), selection)
    if manifest != expected:
        raise ValueError("manifest differs from the registered design or evaluator")
    outcomes = [slot | {"thresholds": audit_world(archive / slot["id"], slot, thresholds)}
                for slot in expected["slots"]]
    passes = {str(t): {stratum: sum(row["thresholds"][str(t)]["status"] == "pass" for row in outcomes
                                   if row["stratum"] == stratum) for stratum in STRATA} for t in thresholds}
    result = {"manifest": manifest, "passes": passes, "outcomes": outcomes}
    if mode == "development":
        result["selected_threshold"] = next((t for t in THRESHOLDS
            if passes[str(t)][STRATA[0]] >= DECISION["minimum_development_iid_passes"]
            and passes[str(t)][STRATA[1]] >= DECISION["minimum_development_sticky_passes"]), None)
    elif mode == "validation":
        n, tail, iid, sticky = validation_counts()
        iid_passes, sticky_passes = (passes[str(thresholds[0])][s] for s in STRATA)
        result["iid_failure_upper_millionths"] = upper_bound_millionths(n, n - iid_passes, tail)
        result["sticky_success_lower_millionths"] = 10**6 - upper_bound_millionths(n, n - sticky_passes, tail)
        result["pass"] = iid_passes >= iid and sticky_passes >= sticky
    return result


def build_manifest(mode, evaluator_digest, selection):
    manifest = {"protocol_sha256": sha256(PROTOCOL_BYTES).hexdigest(), "mode": mode,
                "evaluator_sha256": evaluator_digest, "slots": list(roster(mode))}
    if mode == "validation":
        if selection is None or selection["evaluator_sha256"] != evaluator_digest:
            raise ValueError("validation requires the frozen development report and evaluator")
        manifest["selection"] = selection
    elif selection is not None:
        raise ValueError("development evidence applies only to validation")
    return manifest


def load_selection(archive):
    data = (archive / "report.json").read_bytes()
    report = audit(archive)
    if report["manifest"]["mode"] != "development" or json.loads(data) != report:
        raise ValueError("development requires a finalized, reproducible report")
    threshold = report["selected_threshold"]
    if threshold is None:
        raise ValueError("no development threshold qualified")
    return {"threshold": threshold, "report_sha256": sha256(data).hexdigest(),
            "evaluator_sha256": report["manifest"]["evaluator_sha256"]}


def run_panel(mode, evaluator, output, selection=None):
    evaluator = evaluator.resolve(strict=True)
    manifest = build_manifest(mode, sha256(evaluator.read_bytes()).hexdigest(), selection)
    output = output.resolve()
    output.mkdir()
    evaluator = Path(shutil.copy2(evaluator, output / "clab-eval"))
    if sha256(evaluator.read_bytes()).hexdigest() != manifest["evaluator_sha256"]:
        raise ValueError("evaluator changed while copying")
    write_json(output / "manifest.json", manifest)
    thresholds = [selection["threshold"]] if selection else THRESHOLDS
    for slot in manifest["slots"]:
        directory = output / slot["id"]
        directory.mkdir()
        trace = directory / "trace.cltr"
        data = world_trace(slot)
        trace.write_bytes(data)
        receipt = {"trace_sha256": sha256(data).hexdigest(), "reports": {}}
        for threshold in thresholds:
            command = [evaluator, "--categorical-context-states", *map(str, ARGUMENTS), str(threshold), trace]
            try:
                result = subprocess.run(command, capture_output=True, text=True,
                                        timeout=PROTOCOL["execution"]["timeout_seconds_per_score"])
                report = {"exit": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
            except (OSError, subprocess.TimeoutExpired) as error:
                report = {"exit": None, "error": str(error)}
            receipt["reports"][str(threshold)] = report
            write_json(directory / "receipt.json", receipt)
    report = audit(output, selection)
    write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("plan")
    for mode in ("smoke", "development"):
        command = commands.add_parser(mode)
        command.add_argument("--eval", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
    validation = commands.add_parser("validation")
    validation.add_argument("--development", type=Path, required=True)
    validation.add_argument("--out", type=Path, required=True)
    inspection = commands.add_parser("audit")
    inspection.add_argument("archive", type=Path)
    inspection.add_argument("--development", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            n, tail, iid, sticky = validation_counts()
            result = {"protocol": PROTOCOL, "worlds_per_validation_stratum": n, "tail_error_per_bound": str(tail),
                      "minimum_validation_iid_passes": iid, "minimum_validation_sticky_passes": sticky}
        elif args.mode in ("smoke", "development"):
            result = run_panel(args.mode, args.eval, args.out)
        else:
            selection = load_selection(args.development) if args.development else None
            if args.mode == "validation":
                result = run_panel("validation", args.development / "clab-eval", args.out, selection)
            else:
                result = audit(args.archive, selection)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
