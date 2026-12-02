"""Run and audit the fixed high-cardinality F21 development panel."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
from statistics import median
from time import perf_counter_ns

from calibrate_context_gain import PROTOCOL as PARENT, PROTOCOL_BYTES as PARENT_BYTES
from calibrate_context_gain import THRESHOLD, WINDOW, binary_labels, call, encode_world, score_receipt
from calibrate_context_states import checked_state_row
from calibrate_motifs import FrameRandom, write_json


PROTOCOL_PATH = Path(__file__).resolve().parents[1] / "protocols/E01-F21-context-cardinality.json"
PROTOCOL_BYTES = PROTOCOL_PATH.read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
STRATA = PROTOCOL["strata"]
ALPHABETS = PROTOCOL["alphabet_sizes"]
STATUSES = ("positive", "negative", "unresolved", "unstarted")


def digest(data):
    return sha256(data).hexdigest()


def design(mode):
    if digest(PARENT_BYTES) != PROTOCOL["parent_protocol_sha256"]:
        raise ValueError("parent context calibration differs from registration")
    window = WINDOW | {"train": PROTOCOL["training_snapshots"]}
    test_start = window["train"] + window["guard"]
    warmup = 7 + window["horizon"]
    targets = {"first_zero_based_index": test_start + warmup, "count": window["test"] - warmup}
    if targets != PROTOCOL["matched_targets"]:
        raise ValueError("scored targets differ from registration")
    if (PROTOCOL["reference_alphabet"] != WINDOW["alphabet"] or WINDOW["alphabet"] not in ALPHABETS
            or any(a < 2 or max(ALPHABETS) % a or a % 2 for a in ALPHABETS)):
        raise ValueError("registered alphabets do not admit nested binary aliases")
    count = PROTOCOL["population"][f"{mode}_per_stratum"]
    slots = []
    for stratum in STRATA:
        for index in range(count):
            namespace = f"{PROTOCOL['protocol']}\n{mode}\n{stratum}\n{index}\n"
            slots.append({"id": f"{stratum}-{index:03}", "stratum": stratum,
                          "seed": digest((namespace + "binary").encode()),
                          "alias_seed": digest((namespace + "alias").encode())})
    return {"mode": mode, "protocol_sha256": digest(PROTOCOL_BYTES), "matched_targets": targets,
            "cells": {str(a): window | {"alphabet": a} for a in ALPHABETS}, "slots": slots}


def world_labels(slot, cells):
    window = next(iter(cells.values()))
    count = sum(window[key] for key in ("train", "guard", "test"))
    bits = binary_labels(slot, count)
    alias_rng = FrameRandom(slot["alias_seed"])
    aliases = [alias_rng.below(max(ALPHABETS) // 2) for _ in bits]
    for name, config in cells.items():
        half = config["alphabet"] // 2
        yield name, [bit + 2 * (alias % half) for bit, alias in zip(bits, aliases)]


def audit_cell(directory, slot, window, labels):
    if not directory.exists():
        return {"status": "unstarted"}
    try:
        trace = (directory / "trace.cltr").read_bytes()
        receipt_bytes = (directory / "receipt.json").read_bytes()
        receipt = json.loads(receipt_bytes)
        trace_sha = digest(trace)
        if receipt["trace_sha256"] != trace_sha or trace != encode_world(slot, labels):
            raise ValueError("trace or receipt digest differs from the registered cell")
        row, _ = checked_state_row(receipt, slot, THRESHOLD, PARENT | {"window": window})
        elapsed = receipt["elapsed_ns"]
        if type(elapsed) is not int or elapsed < 0 or receipt["stderr"]:
            raise ValueError("invalid elapsed time or unexpected evaluator stderr")
        return call(row) | {
            "used_depths": list(map(int, row["context_depth_counts"].split()))[:window["depth"] + 1],
            "supported_contexts": int(row["supported_contexts"]),
            "trained_states": int(row["trained_states"]),
            "elapsed_ns": elapsed,
            "trace_sha256": trace_sha, "receipt_sha256": digest(receipt_bytes),
        }
    except (OSError, KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError) as error:
        return {"status": "unresolved", "reason": str(error)}


def summarize(worlds, cells):
    reference = str(PROTOCOL["reference_alphabet"])
    summaries, contrasts = {}, {}
    for stratum in STRATA:
        group = [world["cells"] for world in worlds if world["stratum"] == stratum]
        summaries[stratum], contrasts[stratum] = {}, {}
        for name, window in cells.items():
            rows = [world[name] for world in group]
            status = Counter(row["status"] for row in rows)
            scored = [row for row in rows if "used_depths" in row]
            used = [sum(row["used_depths"][d] for row in scored) for d in range(window["depth"] + 1)]
            times = [row["elapsed_ns"] for row in scored]
            gain = [float(row["gain_bits_per_symbol"]) for row in scored]
            summaries[stratum][name] = {
                "status": {label: status[label] for label in STATUSES},
                "used_depths": used,
                "median_elapsed_ms": median(times) / 1e6 if times else None,
                "median_gain_bits_per_symbol": median(gain) if gain else None,
            }
            if name != reference:
                contrasts[stratum][name] = {
                    "from_alphabet": int(reference),
                    "transitions": dict(Counter(f"{world[reference]['status']}->{world[name]['status']}"
                                               for world in group)),
                    "verified_pairs": sum("used_depths" in world[reference] and "used_depths" in world[name]
                                          for world in group),
                }
    return {"by_alphabet": summaries, "contrasts_from_reference": contrasts}


def manifest_for(mode, evaluator):
    return design(mode) | {"evaluator_sha256": digest(evaluator.read_bytes())}


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in ("smoke", "development") or manifest != manifest_for(mode, output / "clab-eval"):
        raise ValueError("archive differs from the registered roster or evaluator")
    cells = manifest["cells"]
    reference = str(PROTOCOL["reference_alphabet"])
    worlds = []
    for slot in manifest["slots"]:
        results = {name: audit_cell(output / slot["id"] / name, slot, cells[name], labels)
                   for name, labels in world_labels(slot, cells)}
        for result in results.values():
            if "used_depths" in result and "used_depths" in results[reference]:
                result["gain_change_from_reference"] = (
                    float(result["gain_bits_per_symbol"]) - float(results[reference]["gain_bits_per_symbol"]))
        worlds.append(slot | {"cells": results})
    return {"manifest": manifest, "worlds": worlds} | summarize(worlds, cells)


def run(mode, evaluator, output):
    evaluator = evaluator.resolve(strict=True)
    manifest = manifest_for(mode, evaluator)
    output.mkdir()
    executable = shutil.copy2(evaluator, output / "clab-eval")
    if manifest != manifest_for(mode, executable):
        raise ValueError("evaluator changed while copying")
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        for name, labels in world_labels(slot, manifest["cells"]):
            root = output / slot["id"] / name
            root.mkdir(parents=True)
            trace = root / "trace.cltr"
            data = encode_world(slot, labels)
            trace.write_bytes(data)
            start = perf_counter_ns()
            receipt = score_receipt(executable, trace, manifest["cells"][name])
            receipt.update(elapsed_ns=perf_counter_ns() - start, trace_sha256=digest(data))
            write_json(root / "receipt.json", receipt)
    report = audit(output)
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
    commands.add_parser("audit").add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            result = design("development")
        elif args.mode == "audit":
            result = audit(args.archive)
        else:
            result = run(args.mode, args.eval, args.out)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
