"""Run and audit the registered matched context gain ablation."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
from statistics import median
import subprocess
from time import perf_counter_ns

from calibrate_context_gain import PROTOCOL as PARENT, PROTOCOL_BYTES as PARENT_BYTES
from calibrate_context_gain import STRATA, THRESHOLD, WINDOW, binary_labels, call, encode_world
from calibrate_context_states import checked_state_row
from calibrate_motifs import write_json


PROTOCOL_BYTES = (Path(__file__).resolve().parents[1] /
                  "protocols/E01-T09-context-budget-horizon.json").read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
BUDGETS = PROTOCOL["training_snapshots"]
WINDOWS = {item["horizon"]: item for item in PROTOCOL["windows"]}
FULL_SIZE = sum(WINDOW[k] for k in ("train", "guard", "test"))
STATUSES = ("positive", "negative", "unresolved", "unstarted")


def cell_name(budget, horizon):
    return f"train_{budget}_h{horizon}"


def design():
    if sha256(PARENT_BYTES).hexdigest() != PROTOCOL["parent_protocol_sha256"]:
        raise ValueError("parent calibration protocol differs from registration")
    cells = {}
    for budget in BUDGETS:
        for horizon, limits in WINDOWS.items():
            cutoff = WINDOW["train"] + limits["guard"] + 7 + horizon
            size = WINDOW["train"] + limits["guard"] + limits["test"]
            if size != FULL_SIZE or {"first_zero_based_index": cutoff, "count": size - cutoff} != PROTOCOL["matched_targets"]:
                raise ValueError("cell targets differ from registered matched targets")
            cells[cell_name(budget, horizon)] = WINDOW | limits | {"train": budget}
    return cells


def roster(mode):
    for stratum in STRATA:
        for i in range(PROTOCOL["population"][f"{mode}_per_stratum"]):
            namespace = f"{PROTOCOL['protocol']}\n{mode}\n{stratum}\n{i}\n"
            yield {"id": f"{stratum}-{i:03}", "stratum": stratum, "seed": sha256(namespace.encode()).hexdigest()}


def manifest_for(mode, executable):
    return {"protocol_sha256": sha256(PROTOCOL_BYTES).hexdigest(),
            "evaluator_sha256": sha256(executable.read_bytes()).hexdigest(),
            "mode": mode, "cells": design(), "slots": list(roster(mode))}


def world_traces(slot):
    labels = binary_labels(slot, FULL_SIZE)
    return {budget: encode_world(slot, labels[WINDOW["train"] - budget:]) for budget in BUDGETS}


def audit_world(output, slot, cells):
    root = output / slot["id"]
    if not root.exists():
        return {name: {"status": "unstarted"} for name in cells}
    traces = world_traces(slot)
    checked = {}
    for budget, expected in traces.items():
        path = root / f"train-{budget}.cltr"
        try:
            if path.read_bytes() != expected:
                raise ValueError("trace differs from registered world")
        except (OSError, ValueError) as error:
            checked[budget] = str(error)
    results = {}
    for name, window in cells.items():
        budget = window["train"]
        if budget in checked:
            results[name] = {"status": "unresolved", "reason": checked[budget]}
            continue
        path = root / f"{name}.json"
        if not path.exists():
            results[name] = {"status": "unstarted"}
            continue
        try:
            receipt = json.loads(path.read_bytes())
            if receipt["trace_sha256"] != sha256(traces[budget]).hexdigest():
                raise ValueError("receipt digest differs from validated trace")
            row, _ = checked_state_row(receipt, slot, THRESHOLD, PARENT | {"window": window})
            elapsed = receipt["elapsed_ns"]
            if type(elapsed) is not int or elapsed < 0:
                raise ValueError("invalid elapsed time")
            results[name] = call(row) | {"elapsed_ns": elapsed}
        except (OSError, KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError) as error:
            results[name] = {"status": "unresolved", "reason": str(error)}
    return results


def summarize(outcomes, cells):
    summaries, contrasts = {}, {}
    for stratum in STRATA:
        worlds = [row["cells"] for row in outcomes if row["stratum"] == stratum]
        summaries[stratum] = {}
        for name in cells:
            counts = Counter(world[name]["status"] for world in worlds)
            times = [world[name]["elapsed_ns"] for world in worlds if "elapsed_ns" in world[name]]
            summaries[stratum][name] = {status: counts[status] for status in STATUSES} | {
                "median_elapsed_ms": median(times) / 10**6 if times else None,
            }
        pairs = [(cell_name(WINDOW["train"], horizon), cell_name(budget, horizon))
                 for horizon in WINDOWS for budget in BUDGETS if budget != WINDOW["train"]]
        pairs.extend((cell_name(budget, 1), cell_name(budget, 4)) for budget in BUDGETS)
        contrasts[stratum] = [
            {"from": source, "to": target,
             "transitions": dict(Counter(f"{world[source]['status']}->{world[target]['status']}" for world in worlds))}
            for source, target in pairs
        ]
    return {"cells": summaries, "contrasts": contrasts}


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in ("smoke", "ablation") or manifest != manifest_for(mode, output / "clab-eval"):
        raise ValueError("archive differs from registered manifest or evaluator")
    cells = manifest["cells"]
    outcomes = [slot | {"cells": audit_world(output, slot, cells)} for slot in manifest["slots"]]
    return {"manifest": manifest, "outcomes": outcomes} | summarize(outcomes, cells)


def run_panel(mode, evaluator, output):
    evaluator = evaluator.resolve(strict=True)
    manifest = manifest_for(mode, evaluator)
    output = output.resolve()
    output.mkdir()
    executable = Path(shutil.copy2(evaluator, output / "clab-eval"))
    if manifest != manifest_for(mode, executable):
        raise ValueError("evaluator changed while copying")
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        root = output / slot["id"]
        root.mkdir()
        traces = world_traces(slot)
        for budget, data in traces.items():
            (root / f"train-{budget}.cltr").write_bytes(data)
        for name, window in manifest["cells"].items():
            budget = window["train"]
            trace = root / f"train-{budget}.cltr"
            args = [window[key] for key in ("train", "guard", "test", "site", "alphabet", "depth", "horizon")]
            command = [executable, "--categorical-context-adjustment", *map(str, (*args, THRESHOLD)), trace]
            start = perf_counter_ns()
            try:
                result = subprocess.run(command, capture_output=True, text=True,
                                        timeout=PARENT["execution"]["timeout_seconds_per_score"])
                receipt = {"exit": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
            except (OSError, subprocess.TimeoutExpired) as error:
                receipt = {"exit": None, "error": str(error)}
            receipt.update(elapsed_ns=perf_counter_ns() - start, trace_sha256=sha256(traces[budget]).hexdigest())
            write_json(root / f"{name}.json", receipt)
    report = audit(output)
    write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("plan")
    for mode in ("smoke", "ablation"):
        command = commands.add_parser(mode)
        command.add_argument("--eval", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
    commands.add_parser("audit").add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            result = {"cells": design(), "matched_targets": PROTOCOL["matched_targets"],
                      "ablation_worlds": len(list(roster("ablation")))}
        elif args.mode == "audit":
            result = audit(args.archive)
        else:
            result = run_panel(args.mode, args.eval, args.out)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
