"""Calibrate lifecycle tracking after two motifs are nominated on the same traces."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import json
from pathlib import Path
import shutil

from calibrate_joint_confirmation import CHECKPOINTS, FAMILIES, PANEL as ADMISSION
from calibrate_joint_confirmation import evaluate as evaluate_prefix, fixture, plan as admission_plan
from calibrate_lifecycle import inspect_probe_frames, probe_fold_id, probe_window
from calibrate_motifs import load_protocol, rejection_ceiling, seeded_slot, upper_bound_millionths, write_json
from calibrate_multi_motif_lifecycle import FIRST, PANEL as MULTI, PROBES as PREVIOUS_TIMELINES
from check_extractor_history import PROTOCOL as HISTORY, compact, digest
from motif_history import COVERAGE_INPUT_SCHEMA, MODEL, categorical_definition, replay


PANEL = load_protocol("E01-F10-F18-joint-lifecycle.json", ADMISSION.command)
NAMESPACE = PANEL.data["protocol"]
POPULATION = PANEL.data["population"]
STRATA = POPULATION["strata"]
TIMELINES = PREVIOUS_TIMELINES | PANEL.data["extra_timelines"]
TARGETS = {name: categorical_definition(pattern)[0] for name, pattern in FAMILIES.items()}
TARGET_NAMES = {identity: name for name, identity in TARGETS.items()}
BITS = categorical_definition(FAMILIES["A"])[1]
FOLD_START = sum(ADMISSION.split[:2])


def plan():
    if (PANEL.data["joint_confirmation_sha256"] != ADMISSION.digest
            or PANEL.data["multi_motif_lifecycle_sha256"] != MULTI.digest):
        raise ValueError("joint lifecycle protocol pins different admission or lifecycle calibration")
    decision = PANEL.data["decision"]
    n = POPULATION["histories_per_stratum"]
    tail = Fraction(*decision["family_error"]) / len(STRATA)
    floor = n - rejection_ceiling(n, 1 - Fraction(*decision["minimum_correct_history_rate"]), tail)
    return {"protocol": NAMESPACE, "protocol_sha256": PANEL.digest, "histories_per_stratum": n,
            "minimum_correct_histories": floor, "tail_error_per_bound": str(tail),
            "prefix_tail_cutoff": admission_plan()["window_tail_cutoff"]}


def roster(mode):
    key = "smoke_histories_per_stratum" if mode == "smoke" else "histories_per_stratum"
    return [seeded_slot(NAMESPACE, mode, name, i) for name in STRATA for i in range(POPULATION[key])]


def probe_fixture(mode, history, checkpoint, timeline, prefix_history):
    kind = timeline[checkpoint - FIRST]["input"]
    slot = seeded_slot(NAMESPACE + "-probe", mode, history["id"], checkpoint)
    if kind == "gap":
        return slot, None
    origin = int(kind.split(":")[1]) if isinstance(kind, str) and kind.startswith("copy:") else checkpoint
    if origin < FIRST:
        _, frames = fixture(mode, prefix_history, origin, namespace=NAMESPACE + "-prefix")
    else:
        recipe = {role: [origin] for role in FAMILIES} | {"shared": []}
        _, frames = fixture(mode, history, origin, namespace=NAMESPACE + "-probe", recipe=recipe)
        source = timeline[origin - FIRST]["input"]
        if source == "short":
            frames.pop()
        if isinstance(source, list):
            for i in range(FOLD_START, len(frames)):
                reversal = {label: replacement
                            for family, state in zip(FAMILIES.values(), source, strict=True)
                            if state == "absent" or (state == "mixed" and i > FOLD_START)
                            for label, replacement in zip(family, reversed(family), strict=True)}
                frames[i] = [reversal.get(label, label) for label in frames[i]]
    if origin != checkpoint:
        sites = ADMISSION.split[3]
        frames[:FOLD_START] = [list(range(50000 + row * sites, 50000 + (row + 1) * sites))
                               for row in range(FOLD_START)]
    return slot, frames


def total(count):
    return {"types": count, "definition_bits": count * BITS}


def matches_bounds(row, counts, field, exact):
    low, high = counts
    return (row[field] == {"lower": total(low), "upper": total(high)}
            and row[exact] == (total(low) if low == high else None))


def inspect_timeline(directory, mode, history, prefix_history, timeline, registered, inspector):
    scope = history["id"]
    prefix_folds = {}
    for checkpoint in CHECKPOINTS:
        _, frames = fixture(mode, prefix_history, checkpoint, namespace=NAMESPACE + "-prefix")
        prefix_folds[probe_fold_id(scope, frames[FOLD_START:])] = checkpoint
    seen_by_motif = {identity: prefix_folds.copy() for identity in registered}
    windows, details, failures = [], [], []
    for checkpoint in range(FIRST, FIRST + len(timeline)):
        window = {"checkpoint": checkpoint, "motifs": [], "checked_absent": []}
        try:
            slot, frames = probe_fixture(mode, history, checkpoint, timeline, prefix_history)
            observed = inspect_probe_frames(directory, checkpoint, slot, frames, inspector,
                                            PANEL.data["execution"]["seconds_per_inspection"])
            evidence = {}
            for identity, record in registered.items():
                pattern = record["pattern"]
                result, evidence[identity] = probe_window(checkpoint, scope, observed, pattern, seen_by_motif[identity],
                                                          split=ADMISSION.split)
                window["motifs"].extend(result["motifs"])
                if evidence[identity]["evidence"] == "absent":
                    window["checked_absent"].append(pattern)
        except (KeyError, OSError, TypeError, ValueError) as error:
            failures.append({"checkpoint": checkpoint, "reason": str(error)})
            window = {"checkpoint": checkpoint, "motifs": [], "checked_absent": []}
            evidence = {}
        windows.append(window)
        details.append(evidence)
    return windows, details, failures


def assess(row, expected, evidence, admission):
    motifs = {item["id"]: item for item in row["motifs"]}
    states = [motifs.get(identity, {}).get("state") for identity in TARGETS.values()]
    chronological = {identity: item["confirmed_at"] for identity, item in motifs.items()
                     if item["confirmed_at"] is not None}
    events = sorted(f"{TARGET_NAMES.get(event['id'], event['id'])}:{event['kind']}" for event in row["events"])
    kind = expected["input"]
    if isinstance(kind, list):
        evidence_expected = kind
    else:
        label = "stale_copy" if kind.startswith("copy:") else kind
        evidence_expected = [label] * len(TARGETS)
    checks = {
        "states": all(value == wanted if wanted is not None else value in (None, "unknown_coverage")
                      for value, wanted in zip(states, expected["states"], strict=True)),
        "events": events == sorted(expected["events"]),
        "admission_stable": chronological == admission,
        "archive": row["archived"] == total(sum(state is not None for state in expected["states"])),
        "active": matches_bounds(row, expected["active"], "active_bounds", "active"),
    }
    observed = []
    occurrence_count = ADMISSION.split[2]
    for identity, tag, wanted in zip(TARGETS.values(), evidence_expected, expected["states"], strict=True):
        detail = evidence.get(identity, {})
        observed.append(detail.get("evidence"))
        if wanted is None:
            checks[f"unadmitted_{identity}"] = not detail and identity not in chronological
            continue
        checks[f"check_{identity}"] = detail.get("evidence") == tag
        if tag == "stale_copy":
            checks[f"copy_{identity}"] = detail.get("copy_of") == int(kind.split(":")[1])
        n = occurrence_count if tag == "present" else 0 if tag == "absent" else None
        checks[f"occurrences_{identity}"] = motifs.get(identity, {}).get("occurrences") == n
    if "retained" in expected:
        checks["retained"] = matches_bounds(row, expected["retained"], "retained_bounds", "retained_at_lag")
    return {"checkpoint": row["checkpoint"], "states": states, "evidence": observed, "events": events,
            "active": row["active_bounds"], "retained": row["retained_bounds"],
            "differences": [key for key, passed in checks.items() if not passed]}


def evaluate(directory, mode, history, tools, cutoff):
    if tools:
        directory.mkdir()
    if not directory.exists():
        return {"status": "unstarted", "probes": []}
    evaluator, inspector = tools or (None, None)
    stratum = STRATA[history["stratum"]]
    prefix_history = history | {"stratum": stratum["prefix"]}
    prefix_dir = directory / "prefix"
    prefix = evaluate_prefix(prefix_dir, mode, prefix_history, evaluator, cutoff, namespace=NAMESPACE + "-prefix")
    prefix_status = prefix["status"]
    header = {"schema": COVERAGE_INPUT_SCHEMA, "scope": history["id"], "model": MODEL, "policy": HISTORY.data["policy"]}
    prefix_windows, registered, pending = [], {}, {}
    resolved = prefix_status not in ("unstarted", "unresolved")
    if resolved:
        records = (prefix_dir / "windows.jsonl").read_text(encoding="utf-8").splitlines()
        archived_header, *prefix_windows = [json.loads(line) for line in records]
        if archived_header != header:
            raise ValueError("confirmation and lifecycle must use the same history scope and policy")
        confirmed = prefix["confirmations"]
        checkpoint = replay(header, prefix_windows)["windows"][-1]
        registered = {item["id"]: item for item in checkpoint["motifs"] if item["id"] in confirmed}
        pending = {TARGET_NAMES[item["id"]]: item["support_windows"] for item in checkpoint["motifs"]
                   if item["id"] in TARGET_NAMES and item["confirmed_at"] is None}
    confirmed_at = {identity: item["confirmed_at"] for identity, item in registered.items()}
    timeline = TIMELINES[stratum["timeline"]]
    windows, details, failures = inspect_timeline(directory, mode, history, prefix_history, timeline, registered, inspector)
    all_windows = prefix_windows + windows
    stream = "".join(compact(record) + "\n" for record in (header, *all_windows))
    path = directory / "windows.jsonl"
    if tools:
        path.write_text(stream, encoding="utf-8")
    elif not path.is_file() or path.read_text(encoding="utf-8") != stream:
        failures.append({"reason": "scoped history stream differs from archived receipts"})
    history_rows = replay(header, all_windows)["windows"][-len(windows):]
    probes = [assess(row, target, info, confirmed_at) for row, target, info in zip(history_rows, timeline, details, strict=True)]
    expected = {TARGETS[name] for name in stratum["admit"]}
    if not resolved or failures:
        status = "unresolved"
    elif confirmed_at.keys() - expected:
        status = "unexpected_admission"
    elif confirmed_at.keys() != expected:
        status = "missed_admission"
    elif any(pending.get(name) != count for name, count in stratum.get("pending", {}).items()):
        status = "incorrect_prefix"
    else:
        status = "incorrect_lifecycle" if any(probe["differences"] for probe in probes) else "correct"
    return {"status": status, "prefix_status": prefix_status, "confirmed_at": confirmed_at,
            "pending_supports": pending, "probes": probes, "failures": failures}


def summarize(mode, manifest, histories):
    design = manifest["design"]
    strata = {}
    for name in STRATA:
        selected = [row for row in histories if row["stratum"] == name]
        counts = Counter(row["status"] for row in selected)
        result = {"histories": len(selected), "statuses": dict(counts),
                  "events": dict(Counter(event for row in selected for probe in row["probes"] for event in probe["events"]))}
        if mode == "run":
            failure = len(selected) - counts["correct"]
            upper = upper_bound_millionths(len(selected), failure, Fraction(design["tail_error_per_bound"]))
            result.update(correct_rate_lower_millionths=10**6 - upper,
                          passed=counts["correct"] >= design["minimum_correct_histories"])
        strata[name] = result
    passed = (all(row["status"] == "correct" for row in histories) if mode == "smoke"
              else all(stratum["passed"] for stratum in strata.values()))
    return {"mode": mode, "design": design, "tools_sha256": manifest["tools_sha256"], "histories": len(histories),
            "ledger_sha256": digest(compact(histories).encode()), "strata": strata, "passed": passed}


def panel(mode, output, sources=None):
    slots, design = roster(mode), plan()
    if sources:
        output.mkdir()
    binaries = tuple((output / name).resolve() for name in ("clab-eval", "clab-inspect"))
    if sources:
        for source, binary in zip(sources, binaries, strict=True):
            shutil.copy2(source, binary)
    manifest = {"mode": mode, "design": design, "slots": slots,
                "tools_sha256": {binary.name: digest(binary.read_bytes()) for binary in binaries}}
    path = output / "manifest.json"
    if sources:
        write_json(path, manifest)
    elif json.loads(path.read_text(encoding="utf-8")) != manifest:
        raise ValueError("archive manifest or tools differ from the registration")
    cutoff = Fraction(design["prefix_tail_cutoff"])

    def visit(slot):
        result = evaluate(output / slot["id"], mode, slot, binaries if sources else None, cutoff)
        return {"id": slot["id"], "stratum": slot["stratum"], **result}

    if sources:
        with ThreadPoolExecutor(max_workers=PANEL.data["execution"]["workers"]) as workers:
            histories = list(workers.map(visit, slots))
    else:
        histories = list(map(visit, slots))
    report = summarize(mode, manifest, histories)
    if sources:
        write_json(output / "ledger.json", histories)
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
            mode = json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))["mode"]
            if mode not in ("smoke", "run"):
                raise ValueError("unrecognized joint lifecycle roster")
            result = panel(mode, args.output)
        else:
            result = panel(args.action, args.output, (args.evaluator, args.inspector))
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
