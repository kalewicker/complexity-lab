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


PROTOCOL_DIR = Path(__file__).resolve().parents[1] / "protocols"
PROTOCOL_FILES = {"budget-horizon": "E01-T09-context-budget-horizon.json",
                  "depth": "E01-T09-context-depth-ablation.json"}
PROTOCOL_BYTES = (PROTOCOL_DIR / PROTOCOL_FILES["budget-horizon"]).read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
FULL_SIZE = sum(WINDOW[k] for k in ("train", "guard", "test"))
STATUSES = ("positive", "negative", "unresolved", "unstarted")


def cell_name(budget, horizon):
    return f"train_{budget}_h{horizon}"


def design(protocol=PROTOCOL):
    if sha256(PARENT_BYTES).hexdigest() != protocol["parent_protocol_sha256"]:
        raise ValueError("parent calibration protocol differs from registration")
    cells = {}
    for budget in protocol["training_snapshots"]:
        for limits in protocol["windows"]:
            horizon = limits["horizon"]
            cutoff = WINDOW["train"] + limits["guard"] + 7 + horizon
            size = WINDOW["train"] + limits["guard"] + limits["test"]
            if size != FULL_SIZE or {"first_zero_based_index": cutoff, "count": size - cutoff} != protocol["matched_targets"]:
                raise ValueError("cell targets differ from registered matched targets")
            cells[cell_name(budget, horizon)] = WINDOW | limits | {"train": budget}
    if "context_depths" in protocol:
        if len(cells) != 1:
            raise ValueError("depth ablation must fix the forecast window")
        window, = cells.values()
        return {f"depth_{depth}": window | {"depth": depth} for depth in protocol["context_depths"]}
    return cells


def roster(mode, protocol=PROTOCOL):
    for stratum in STRATA:
        for i in range(protocol["population"][f"{mode}_per_stratum"]):
            namespace = f"{protocol['protocol']}\n{mode}\n{stratum}\n{i}\n"
            yield {"id": f"{stratum}-{i:03}", "stratum": stratum, "seed": sha256(namespace.encode()).hexdigest()}


def manifest_for(mode, executable, protocol_bytes=PROTOCOL_BYTES):
    protocol = json.loads(protocol_bytes)
    return {"protocol_sha256": sha256(protocol_bytes).hexdigest(),
            "evaluator_sha256": sha256(executable.read_bytes()).hexdigest(),
            "mode": mode, "cells": design(protocol), "slots": list(roster(mode, protocol))}


def world_traces(slot, cells):
    labels = binary_labels(slot, FULL_SIZE)
    return {budget: encode_world(slot, labels[WINDOW["train"] - budget:])
            for budget in sorted({window["train"] for window in cells.values()})}


def audit_world(output, slot, cells, include_depths):
    root = output / slot["id"]
    if not root.exists():
        return {name: {"status": "unstarted"} for name in cells}
    traces = world_traces(slot, cells)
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
            if include_depths:
                results[name]["used_depths"] = list(map(int, row["context_depth_counts"].split()))
        except (OSError, KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError) as error:
            results[name] = {"status": "unresolved", "reason": str(error)}
    return results


def summarize(outcomes, cells, protocol):
    include_depths = "context_depths" in protocol
    if include_depths:
        pairs = [("depth_2", name) for name in cells if name != "depth_2"]
    else:
        horizons = [window["horizon"] for window in protocol["windows"]]
        budgets = protocol["training_snapshots"]
        pairs = [(cell_name(WINDOW["train"], horizon), cell_name(budget, horizon))
                 for horizon in horizons for budget in budgets if budget != WINDOW["train"]]
        pairs.extend((cell_name(budget, 1), cell_name(budget, 4)) for budget in budgets)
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
            if include_depths:
                arrays = [world[name]["used_depths"] for world in worlds if "used_depths" in world[name]]
                summaries[stratum][name]["used_depths"] = [sum(values) for values in zip(*arrays)] if arrays else [0] * 9
        contrasts[stratum] = [
            {"from": source, "to": target,
             "transitions": dict(Counter(f"{world[source]['status']}->{world[target]['status']}" for world in worlds))}
            for source, target in pairs
        ]
    return {"cells": summaries, "contrasts": contrasts}


def audit(output, protocol_bytes=PROTOCOL_BYTES):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in ("smoke", "ablation") or manifest != manifest_for(mode, output / "clab-eval", protocol_bytes):
        raise ValueError("archive differs from registered manifest or evaluator")
    protocol = json.loads(protocol_bytes)
    cells = manifest["cells"]
    outcomes = [slot | {"cells": audit_world(output, slot, cells, "context_depths" in protocol)}
                for slot in manifest["slots"]]
    return {"manifest": manifest, "outcomes": outcomes} | summarize(outcomes, cells, protocol)


def run_panel(mode, evaluator, output, protocol_bytes=PROTOCOL_BYTES):
    evaluator = evaluator.resolve(strict=True)
    manifest = manifest_for(mode, evaluator, protocol_bytes)
    output = output.resolve()
    output.mkdir()
    executable = Path(shutil.copy2(evaluator, output / "clab-eval"))
    if manifest != manifest_for(mode, executable, protocol_bytes):
        raise ValueError("evaluator changed while copying")
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        root = output / slot["id"]
        root.mkdir()
        traces = world_traces(slot, manifest["cells"])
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
    report = audit(output, protocol_bytes)
    write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", choices=PROTOCOL_FILES, default="budget-horizon")
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("plan")
    for mode in ("smoke", "ablation"):
        command = commands.add_parser(mode)
        command.add_argument("--eval", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
    commands.add_parser("audit").add_argument("archive", type=Path)
    args = parser.parse_args()
    protocol_bytes = (PROTOCOL_DIR / PROTOCOL_FILES[args.panel]).read_bytes()
    protocol = json.loads(protocol_bytes)
    try:
        if args.mode == "plan":
            result = {"cells": design(protocol), "matched_targets": protocol["matched_targets"],
                      "ablation_worlds": len(list(roster("ablation", protocol)))}
        elif args.mode == "audit":
            result = audit(args.archive, protocol_bytes)
        else:
            result = run_panel(args.mode, args.eval, args.out, protocol_bytes)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
