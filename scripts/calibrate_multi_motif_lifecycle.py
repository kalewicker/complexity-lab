"""Check motif-specific coverage and lifetime totals on a fixed two-motif trace panel."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fractions import Fraction
import json
from pathlib import Path
import shutil

from calibrate_confirmation import evaluate as evaluate_prefix, fixture as prefix_fixture
from calibrate_lifecycle import PANEL as SINGLE, PREFIX, FOLD_START
from calibrate_lifecycle import inspect_probe_frames, plan as single_plan, probe_window
from calibrate_motifs import load_protocol, rejection_ceiling, seeded_slot, upper_bound_millionths
from calibrate_motifs import world_frames, write_json
from check_extractor_history import EXTRACTOR, PROTOCOL as HISTORY, compact, digest
from motif_history import COVERAGE_INPUT_SCHEMA, MODEL, categorical_definition, replay


PANEL = load_protocol("E01-F10-F18-multi-motif-lifecycle.json", EXTRACTOR.command)
PROBES = PANEL.data["probes"]
FIRST = PANEL.data["first_probe_checkpoint"]
PATTERNS = PANEL.data["patterns"]
DEFINITIONS = {name: categorical_definition(pattern) for name, pattern in PATTERNS.items()}
NAMES = {identity: name for name, (identity, _) in DEFINITIONS.items()}
WEIGHTS = {bits for _, bits in DEFINITIONS.values()}
if len(WEIGHTS) != 1:
    raise ValueError("this panel declares two equal-width patterns")
BITS = next(iter(WEIGHTS))
PROBE_LAYOUT = replace(EXTRACTOR, data=EXTRACTOR.data | {
    "population": EXTRACTOR.data["population"] | {"motifs": list(PATTERNS.values())},
})


def plan():
    if PANEL.data["previous_lifecycle_sha256"] != SINGLE.digest:
        raise ValueError("this panel pins a different single-motif lifecycle protocol")
    decision = PANEL.data["decision"]
    n = PANEL.data["population"]["histories_per_stratum"]
    tail = Fraction(*decision["family_error"]) / len(PROBES)
    floor = n - rejection_ceiling(n, 1 - Fraction(*decision["minimum_correct_history_rate"]), tail)
    return {"protocol": PANEL.data["protocol"], "protocol_sha256": PANEL.digest,
            "histories_per_stratum": n, "minimum_correct_histories": floor,
            "tail_error_per_bound": str(tail), "prefix_rank_cutoff": single_plan()["prefix_rank_cutoff"]}


def roster(mode):
    key = "smoke_histories_per_stratum" if mode == "smoke" else "histories_per_stratum"
    return [seeded_slot(PANEL.data["protocol"], mode, name, i)
            for name in PROBES for i in range(PANEL.data["population"][key])]


def probe_fixture(mode, history, checkpoint):
    timeline = PROBES[history["stratum"]]
    kind = timeline[checkpoint - FIRST]["input"]
    slot = seeded_slot(PANEL.data["protocol"], mode, history["id"], checkpoint)
    if kind == "gap":
        return slot, None
    original = int(kind.split(":")[1]) if isinstance(kind, str) and kind.startswith("copy:") else checkpoint
    source = timeline[original - FIRST]["input"]
    layout = seeded_slot(PANEL.data["protocol"], mode, history["id"], original)
    layout["stratum"] = EXTRACTOR.strata[1]
    _, _, test, sites = EXTRACTOR.split
    nuisance = EXTRACTOR.data["population"]["nuisance_label_start"]
    frames = list(world_frames(layout, PROBE_LAYOUT))
    if source == "short":
        frames.pop()
    for i, labels in enumerate(frames):
        mapping = {}
        if i >= FOLD_START and isinstance(source, list):
            for pattern, condition in zip(PATTERNS.values(), source, strict=True):
                if condition == "absent" or (condition == "mixed" and i > FOLD_START):
                    mapping.update(zip(pattern, reversed(pattern), strict=True))
        frames[i] = [label + 1000 * original if label >= nuisance else mapping.get(label, label) for label in labels]
    if len(frames) not in (FOLD_START + test, FOLD_START + test - 1):
        raise ValueError("probe generator produced an invalid fold size")
    if original != checkpoint:
        frames[:FOLD_START] = [list(range(50000 + i * sites, 50000 + (i + 1) * sites)) for i in range(FOLD_START)]
    return slot, frames


def confirmation_channel(directory, mode, history, name, evaluator, cutoff):
    channel = history | {"id": f"{history['id']}-{name}"}
    protocol = replace(PREFIX, data=PREFIX.data | {
        "protocol": PANEL.data["protocol"] + "-prefix", "target_pattern": PATTERNS[name],
        "population": {"strata": {stratum: PREFIX.data["population"]["strata"]["persistence"] for stratum in PROBES},
                       "plant_strata": list(PROBES)},
    })
    result = evaluate_prefix(directory, mode, channel, evaluator, protocol, cutoff)
    windows = {}
    if result["status"] in ("detected", "missed"):
        records = (directory / "windows.jsonl").read_text(encoding="utf-8").splitlines()
        for line in records[1:]:
            row = json.loads(line)
            windows[row["checkpoint"]] = row["motifs"]
    seen = {}
    for stamp in protocol.data["schedule"]["scored_checkpoints"]:
        _, labels = prefix_fixture(mode, channel, stamp, protocol)
        key = digest(compact(["categorical.lifecycle_heldout.v1", history["id"], labels[FOLD_START:]]).encode())
        seen[key] = stamp
    return result["status"], windows, seen


def totals(n):
    return {"types": n, "definition_bits": n * BITS}


def check_bounds(row, expected, field, exact_field):
    low, high = expected
    return (row[field] == {"lower": totals(low), "upper": totals(high)}
            and row[exact_field] == (totals(low) if low == high else None))


def assess(row, target, details, admitted):
    motifs = {item["id"]: item for item in row["motifs"]}
    tracked = {name: motifs.get(identity, {}) for name, (identity, _) in DEFINITIONS.items()}
    states = [motif.get("state") for motif in tracked.values()]
    events = sorted(f"{NAMES.get(event['id'], event['id'])}:{event['kind']}" for event in row["events"])
    kind = target["input"]
    evidence = kind if isinstance(kind, list) else ["stale_copy" if kind.startswith("copy:") else kind] * len(PATTERNS)
    observed = [detail["evidence"] for detail in details.values()]
    covered = sum(item in ("present", "absent") for item in evidence)
    coverage = "complete" if covered == len(PATTERNS) else "partial" if covered else "unknown"
    confirm = {name: motif.get("confirmed_at") for name, motif in tracked.items()}
    checks = {
        "state": states == target["states"],
        "events": events == sorted(target["events"]),
        "archive": row["archived"] == totals(len(PATTERNS)),
        "active": check_bounds(row, target["active"], "active_bounds", "active"),
        "coverage": observed == evidence and row["coverage"] == coverage,
        "confirmation": confirm == admitted,
        "occurrences": [item.get("occurrences") for item in tracked.values()] ==
        [EXTRACTOR.split[2] if item == "present" else 0 if item == "absent" else None for item in evidence],
    }
    if "retained" in target:
        checks["retained"] = check_bounds(row, target["retained"], "retained_bounds", "retained_at_lag")
    if isinstance(kind, str) and kind.startswith("copy:"):
        checks["copy_source"] = all(detail.get("copy_of") == int(kind.split(":")[1]) for detail in details.values())
    return {"checkpoint": row["checkpoint"], "states": states, "evidence": observed, "events": events,
            "active": row["active_bounds"], "retained": row["retained_bounds"],
            "differences": [key for key, passed in checks.items() if not passed]}


def evaluate(directory, mode, history, tools, cutoff):
    if tools:
        directory.mkdir()
    if not directory.exists():
        return {"status": "unstarted", "probes": []}
    evaluator, inspector = tools or (None, None)
    channels = {name: confirmation_channel(directory / name, mode, history, name, evaluator, cutoff)
                for name in PATTERNS}
    prefix_folds = {key: stamp for _, _, seen in channels.values() for key, stamp in seen.items()}
    seen_by_motif = {name: prefix_folds.copy() for name in PATTERNS}
    header = {"schema": COVERAGE_INPUT_SCHEMA, "scope": history["id"], "model": MODEL, "policy": HISTORY.data["policy"]}
    windows = []
    for checkpoint in range(FIRST):
        motifs = [item for _, fold_rows, _ in channels.values() for item in fold_rows.get(checkpoint, [])]
        windows.append({"checkpoint": checkpoint, "motifs": motifs, "checked_absent": []})
    prefix = replay(header, windows)
    admitted = {NAMES[item["id"]]: item["confirmed_at"] for item in prefix["windows"][-1]["motifs"]
                if item["id"] in NAMES and item["confirmed_at"] is not None}
    failures, receipts = [], []
    expected = PROBES[history["stratum"]]
    for checkpoint in range(FIRST, FIRST + len(expected)):
        window = {"checkpoint": checkpoint, "motifs": [], "checked_absent": []}
        try:
            slot, frames = probe_fixture(mode, history, checkpoint)
            inspected = inspect_probe_frames(directory, checkpoint, slot, frames, inspector,
                                             PANEL.data["execution"]["seconds_per_inspection"])
            details = {}
            for name, pattern in PATTERNS.items():
                known = pattern if name in admitted else None
                result, details[name] = probe_window(checkpoint, history["id"], inspected, known, seen_by_motif[name])
                window["motifs"].extend(result["motifs"])
                if details[name]["evidence"] == "absent":
                    window["checked_absent"].append(pattern)
        except (KeyError, OSError, TypeError, ValueError) as error:
            failures.append(checkpoint)
            details = {name: {"evidence": "unresolved", "reason": str(error)} for name in PATTERNS}
            window = {"checkpoint": checkpoint, "motifs": [], "checked_absent": []}
        windows.append(window)
        receipts.append(details)
    stream = "".join(compact(row) + "\n" for row in (header, *windows))
    path = directory / "windows.jsonl"
    if tools:
        path.write_text(stream, encoding="utf-8")
    elif not path.is_file() or path.read_text(encoding="utf-8") != stream:
        failures.append("history_input")
    status_by_channel = {name: data[0] for name, data in channels.items()}
    rows = replay(header, windows)["windows"][FIRST:]
    probes = [assess(row, target, details, admitted) for row, target, details in zip(rows, expected, receipts, strict=True)]
    if failures or any(status in ("unstarted", "unresolved") for status in status_by_channel.values()):
        status = "unresolved"
    elif any(status != "detected" for status in status_by_channel.values()):
        status = "unconfirmed"
    else:
        status = "incorrect" if any(probe["differences"] for probe in probes) else "correct"
    return {"status": status, "confirmed_at": admitted, "channels": status_by_channel, "probes": probes,
            "errors": failures}


def summarize(mode, manifest, rows):
    design = manifest["design"]
    strata = {}
    for name in PROBES:
        selected = [row for row in rows if row["stratum"] == name]
        counts = Counter(row["status"] for row in selected)
        result = {"histories": len(selected), "statuses": dict(counts),
                  "events": dict(Counter(event for row in selected for probe in row["probes"] for event in probe["events"]))}
        if mode == "run":
            miss = len(selected) - counts["correct"]
            bound = upper_bound_millionths(len(selected), miss, Fraction(design["tail_error_per_bound"]))
            result.update(correct_rate_lower_millionths=10**6 - bound,
                          passed=counts["correct"] >= design["minimum_correct_histories"])
        strata[name] = result
    passed = (all(row["status"] in ("correct", "unconfirmed") for row in rows) if mode == "smoke"
              else all(value["passed"] for value in strata.values()))
    return {"mode": mode, "design": design, "tools_sha256": manifest["tools_sha256"],
            "histories": len(rows), "ledger_sha256": digest(compact(rows).encode()), "strata": strata, "passed": passed}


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
    manifest_path = output / "manifest.json"
    if sources:
        write_json(manifest_path, manifest)
    elif json.loads(manifest_path.read_text(encoding="utf-8")) != manifest:
        raise ValueError("archive manifest or tool hashes differ from the registration")
    cutoff = Fraction(design["prefix_rank_cutoff"])

    def visit(slot):
        evidence = evaluate(output / slot["id"], mode, slot, binaries if sources else None, cutoff)
        return {"id": slot["id"], "stratum": slot["stratum"], **evidence}

    if sources:
        with ThreadPoolExecutor(max_workers=PANEL.data["execution"]["workers"]) as executor:
            rows = list(executor.map(visit, slots))
    else:
        rows = list(map(visit, slots))
    report = summarize(mode, manifest, rows)
    if sources:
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
            mode = json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))["mode"]
            if mode not in ("smoke", "run"):
                raise ValueError("unrecognized multi-motif roster")
            result = panel(mode, args.output)
        else:
            result = panel(args.action, args.output, (args.evaluator, args.inspector))
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
