"""Calibrate a confirmed motif's exact lifecycle on a fixed trace panel."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import replace
from fractions import Fraction
import io
import json
from pathlib import Path
import shutil
import subprocess

from calibrate_confirmation import DEPENDENT, evaluate as evaluate_prefix, fixture as prefix_fixture
from calibrate_confirmation import plan as confirmation_plan
from calibrate_motifs import encode_world, load_protocol, rejection_ceiling, seeded_slot
from calibrate_motifs import upper_bound_millionths, world_frames, write_json
from check_extractor_history import EXTRACTOR, PROTOCOL as HISTORY, compact, digest, placements
from motif_history import INPUT_SCHEMA, MODEL, categorical_definition, replay


PANEL = load_protocol("E01-F10-F18-lifecycle-calibration.json", EXTRACTOR.command)
PROBES = PANEL.data["probes"]
FIRST = PANEL.data["first_probe_checkpoint"]
PREFIX = replace(DEPENDENT, data=DEPENDENT.data | {
    "protocol": PANEL.data["protocol"] + "-prefix",
    "population": {
        "strata": {name: DEPENDENT.data["population"]["strata"]["persistent_plant"] for name in PROBES},
        "plant_strata": list(PROBES),
    },
})
FOLD_START = sum(EXTRACTOR.split[:2])
TARGET = HISTORY.data["pattern"]
TARGET_ID, DEFINITION_BITS = categorical_definition(TARGET)


def plan():
    if PANEL.data["confirmation_protocol_sha256"] != DEPENDENT.digest:
        raise ValueError("lifecycle protocol pins a different confirmation calibration")
    confirmation = confirmation_plan(DEPENDENT)
    decision = PANEL.data["decision"]
    tail = Fraction(*decision["family_error"]) / len(PROBES)
    size = PANEL.data["population"]["histories_per_stratum"]
    floor = size - rejection_ceiling(size, 1 - Fraction(*decision["minimum_correct_history_rate"]), tail)
    return {"protocol": PANEL.data["protocol"], "protocol_sha256": PANEL.digest,
            "histories_per_stratum": size, "minimum_correct_histories": floor,
            "tail_error_per_bound": str(tail), "prefix_rank_cutoff": confirmation["window_rank_cutoff"],
            "prefix_scores_per_history": confirmation["scored_windows_per_history"]}


def roster(mode):
    key = "smoke_histories_per_stratum" if mode == "smoke" else "histories_per_stratum"
    return [seeded_slot(PANEL.data["protocol"], mode, name, i)
            for name in PROBES for i in range(PANEL.data["population"][key])]


def probe_trace(mode, history, checkpoint):
    schedule = PROBES[history["stratum"]]
    kind = schedule[checkpoint - FIRST][0]
    slot = seeded_slot(PANEL.data["protocol"], mode, history["id"], checkpoint)
    if kind == "gap":
        return slot, None
    original = int(kind.split(":")[1]) if kind.startswith("copy:") else checkpoint
    source_kind = schedule[original - FIRST][0]
    source = seeded_slot(PANEL.data["protocol"], mode, history["id"], original)
    source["stratum"] = EXTRACTOR.strata[1]
    _, _, test, sites = EXTRACTOR.split
    nuisance = EXTRACTOR.data["population"]["nuisance_label_start"]
    reverse = dict(zip(TARGET, reversed(TARGET), strict=True))
    frames = []
    for frame, row in enumerate(world_frames(source, EXTRACTOR)):
        hidden = frame >= FOLD_START and (source_kind == "absent" or
                                         (source_kind == "mixed" and frame > FOLD_START))
        frames.append([label + 1000 * original if label >= nuisance else reverse[label] if hidden else label
                       for label in row])
    if source_kind == "short":
        frames = frames[:FOLD_START + test - 1]
    if original != checkpoint:
        # Keep the copied held-out frame bytes. Replace training and guard labels.
        frames[:FOLD_START] = [list(range(50000 + i * sites, 50000 + (i + 1) * sites))
                               for i in range(FOLD_START)]
    return slot, frames


def inspect_probe(directory, mode, history, checkpoint, inspector):
    slot, frames = probe_trace(mode, history, checkpoint)
    return inspect_probe_frames(directory, checkpoint, slot, frames, inspector,
                                PANEL.data["execution"]["seconds_per_inspection"])


def inspect_probe_frames(directory, checkpoint, slot, frames, inspector, timeout):
    stem = directory / f"{checkpoint:02}"
    trace, receipt = stem.with_suffix(".cltr"), stem.with_suffix(".json")
    if frames is None:
        if trace.exists() or receipt.exists():
            raise ValueError("observation supplied for the registered gap")
        return None
    expected = encode_world(slot, frames)
    if inspector is not None:
        trace.write_bytes(expected)
        try:
            run = subprocess.run([str(inspector), "--categorical-snapshots", str(trace)], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace",
                                 timeout=timeout)
            record = {"status": "exited", "code": run.returncode, "stdout": run.stdout, "stderr": run.stderr}
        except subprocess.TimeoutExpired:
            record = {"status": "timeout"}
        except OSError as error:
            record = {"status": "launch_failed", "error": str(error)}
        write_json(receipt, record | {"trace_sha256": digest(expected)})
    data = trace.read_bytes()
    record = json.loads(receipt.read_text(encoding="utf-8"))
    if data != expected or record["trace_sha256"] != digest(data):
        raise ValueError("probe trace or receipt digest changed")
    if record["status"] != "exited" or record["code"] != 0:
        raise ValueError("categorical snapshot inspection did not complete")
    reader = csv.DictReader(io.StringIO(record["stdout"]))
    rows = list(reader)
    if reader.fieldnames != ["sequence", "labels"] or any(
            None in row or row["sequence"] != str(i) for i, row in enumerate(rows)):
        raise ValueError("unexpected categorical snapshot sequence")
    decoded = [[int(label) for label in row["labels"].split()] for row in rows]
    if decoded != frames:
        raise ValueError("inspected labels differ from the registered trace")
    return decoded


def probe_fold_id(scope, test):
    return digest(compact(["categorical.lifecycle_heldout.v1", scope, test]).encode())


def probe_window(checkpoint, scope, frames, pattern, seen, *, split=EXTRACTOR.split):
    window = {"checkpoint": checkpoint, "coverage": "unknown", "motifs": []}
    if frames is None:
        return window, {"evidence": "gap"}
    test = frames[sum(split[:2]):]
    if len(test) != split[2]:
        return window, {"evidence": "short"}
    fold = probe_fold_id(scope, test)
    if fold in seen:
        return window, {"evidence": "stale_copy", "copy_of": seen[fold], "heldout_id": fold}
    seen[fold] = checkpoint
    if pattern is None:
        return window, {"evidence": "no_confirmed_definition", "heldout_id": fold}
    hits = placements(test, pattern, nonoverlapping=True)
    matched_frames = len({hit.split(":")[0] for hit in hits})
    detail = {"heldout_id": fold, "matched_frames": matched_frames}
    if 0 < matched_frames < len(test):
        return window, detail | {"evidence": "mixed"}
    window["coverage"] = "complete"
    if not hits:
        return window, detail | {"evidence": "absent"}
    window["motifs"].append({"pattern": pattern, "support_id": fold, "occurrence_ids": hits})
    return window, detail | {"evidence": "present", "occurrence_ids": hits}


def totals(count):
    return None if count is None else {"types": count, "definition_bits": count * DEFINITION_BITS}


def assess(history, expected, details):
    kind, state, events, retained = expected
    checkpoint = history["checkpoint"]
    evidence = "stale_copy" if kind.startswith("copy:") else kind
    target = next((motif for motif in history["motifs"] if motif["id"] == TARGET_ID), {})
    occurrence_count = 3 if evidence == "present" else 0 if evidence == "absent" else None
    checks = {
        "evidence": details["evidence"] == evidence,
        "state": target.get("state") == state,
        "events": history["events"] == [{"kind": event, "id": TARGET_ID} for event in events],
        "active": history["active"] == totals(None if state == "unknown_coverage" else int(state == "active")),
        "archive": history["archived"] == totals(1),
        "occurrences": target.get("occurrences") == occurrence_count,
    }
    if evidence == "stale_copy":
        checks["source"] = details.get("copy_of") == int(kind.split(":")[1])
    if checkpoint >= FIRST + HISTORY.data["policy"]["retention_lag"]:
        checks["retention"] = history["retained_at_lag"] == totals(retained)
    return {"checkpoint": checkpoint, **details, "state": target.get("state"),
            "events": [event["kind"] for event in history["events"]],
            "retained": history["retained_at_lag"], "differing_fields": [key for key, valid in checks.items() if not valid]}


def evaluate(directory, mode, history, tools, cutoff):
    if tools:
        directory.mkdir()
    if not directory.exists():
        return {"status": "unstarted", "probes": []}
    evaluator, inspector = tools or (None, None)
    prefix_directory = directory / "prefix"
    prefix = evaluate_prefix(prefix_directory, mode, history, evaluator, PREFIX, cutoff)
    prefix_stream = prefix_directory / "windows.jsonl"
    if prefix["status"] in ("detected", "missed"):
        header, *windows = [json.loads(line) for line in prefix_stream.read_text(encoding="utf-8").splitlines()]
    else:
        header = {"schema": INPUT_SCHEMA, "scope": history["id"], "model": MODEL, "policy": HISTORY.data["policy"]}
        windows = []
    pattern = None
    if prefix["status"] == "detected":
        observed = replay(header, windows)
        pattern = next(motif["pattern"] for motif in observed["windows"][-1]["motifs"] if motif["id"] == TARGET_ID)
    seen = {}
    for checkpoint in PREFIX.data["schedule"]["scored_checkpoints"]:
        _, frames = prefix_fixture(mode, history, checkpoint, PREFIX)
        seen[probe_fold_id(history["id"], frames[FOLD_START:])] = checkpoint
    failures = []
    details = []
    expected = PROBES[history["stratum"]]
    for checkpoint in range(FIRST, FIRST + len(expected)):
        try:
            frames = inspect_probe(directory, mode, history, checkpoint, inspector)
            window, detail = probe_window(checkpoint, history["id"], frames, pattern, seen)
        except (KeyError, OSError, TypeError, ValueError) as error:
            failures.append(checkpoint)
            window = {"checkpoint": checkpoint, "coverage": "unknown", "motifs": []}
            detail = {"evidence": "unresolved", "reason": str(error)}
        windows.append(window)
        details.append(detail)
    stream = "".join(compact(row) + "\n" for row in (header, *windows))
    path = directory / "windows.jsonl"
    if tools:
        path.write_text(stream, encoding="utf-8")
    elif not path.is_file() or path.read_text(encoding="utf-8") != stream:
        failures.append("history_input")
    historical = replay(header, windows)["windows"][-len(expected):]
    probes = [assess(row, want, detail) for row, want, detail in zip(historical, expected, details, strict=True)]
    if failures or prefix["status"] in ("unstarted", "unresolved"):
        status = "unresolved"
    elif prefix["status"] != "detected":
        status = "unconfirmed"
    else:
        status = "incorrect" if any(row["differing_fields"] for row in probes) else "correct"
    return {"status": status, "confirmed_at": prefix.get("confirmations", {}).get(TARGET_ID),
            "errors": failures, "prefix_status": prefix["status"], "probes": probes}


def summarize(mode, manifest, rows):
    design = manifest["design"]
    strata = {}
    for name in PROBES:
        selected = [row for row in rows if row["stratum"] == name]
        counts = Counter(row["status"] for row in selected)
        admitted = counts["correct"] + counts["incorrect"]
        result = {"histories": len(selected), "statuses": dict(counts), "admitted_and_resolved": admitted,
                  "correct": counts["correct"],
                  "events": dict(Counter(event for row in selected for probe in row["probes"] for event in probe["events"])),
                  "probe_evidence": dict(Counter(probe["evidence"] for row in selected for probe in row["probes"]))}
        if mode == "run":
            adverse = len(selected) - counts["correct"]
            upper = upper_bound_millionths(len(selected), adverse, Fraction(design["tail_error_per_bound"]))
            result.update(correct_rate_lower_millionths=10**6 - upper,
                          passed=counts["correct"] >= design["minimum_correct_histories"])
        strata[name] = result
    passed = (all(row["status"] in ("correct", "unconfirmed") for row in rows) if mode == "smoke"
              else all(value["passed"] for value in strata.values()))
    return {"mode": mode, "design": design, "tools_sha256": manifest["tools_sha256"],
            "histories": len(rows), "ledger_sha256": digest(compact(rows).encode()), "strata": strata, "passed": passed}


def panel(mode, output, supplied_tools=None):
    slots = roster(mode)
    design = plan()
    names = ("clab-eval", "clab-inspect")
    binaries = tuple(output.resolve() / name for name in names)
    if supplied_tools:
        output.mkdir()
        for source, binary in zip(supplied_tools, binaries, strict=True):
            shutil.copy2(source, binary)
    hashes = {name: digest(binary.read_bytes()) for name, binary in zip(names, binaries, strict=True)}
    manifest = {"mode": mode, "design": design, "slots": slots, "tools_sha256": hashes}
    path = output / "manifest.json"
    if supplied_tools:
        write_json(path, manifest)
    elif json.loads(path.read_text(encoding="utf-8")) != manifest:
        raise ValueError("archive manifest or tool hashes differ from the registration")
    cutoff = Fraction(design["prefix_rank_cutoff"])

    def visit(slot):
        evidence = evaluate(output / slot["id"], mode, slot, binaries if supplied_tools else None, cutoff)
        return {"id": slot["id"], "stratum": slot["stratum"], **evidence}

    if supplied_tools:
        with ThreadPoolExecutor(max_workers=PANEL.data["execution"]["workers"]) as workers:
            rows = list(workers.map(visit, slots))
    else:
        rows = list(map(visit, slots))
    report = summarize(mode, manifest, rows)
    if supplied_tools:
        write_json(output / "ledger.json", rows)
        write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("plan")
    for action in ("smoke", "run", "audit"):
        command = actions.add_parser(action)
        command.add_argument("output", type=Path)
        if action != "audit":
            command.add_argument("--evaluator", type=Path, required=True)
            command.add_argument("--inspector", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "plan":
            result = plan()
        elif args.action == "audit":
            manifest = json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))
            if manifest["mode"] not in ("smoke", "run"):
                raise ValueError("unrecognized lifecycle roster")
            result = panel(manifest["mode"], args.output)
        else:
            result = panel(args.action, args.output, (args.evaluator, args.inspector))
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
