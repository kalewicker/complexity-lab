"""Run and audit a matched ablation of the anchored second dictionary entry."""
import argparse
from collections import Counter
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
from statistics import median
from time import perf_counter_ns

from calibrate_motifs import (
    ANCHORED_PROTOCOL as PARENT, checked_rank, encode_world, score_receipt, seeded_slot, world_frames, write_json,
)


PROTOCOL_PATH = (Path(__file__).resolve().parents[1] /
                 "protocols/E01-categorical-motif-dictionary-ablation.json")
PROTOCOL_BYTES = PROTOCOL_PATH.read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
CAPS = PROTOCOL["dictionary_caps"]
RETENTION = PROTOCOL["plant_retained_test_frames"]
NULL, PLANT = PARENT.strata
TRAIN, GUARD, TEST, SITES = PARENT.split
REFERENCE = f"retained_{TEST}"
RANK_CUTOFF = Fraction(*PARENT.data["decision"]["rank_cutoff"])
STATUSES = ("positive_gain", "zero_gain", "negative_gain", "no_pair", "unresolved", "unstarted")


def design(mode):
    if PARENT.digest != PROTOCOL["parent_protocol_sha256"]:
        raise ValueError("parent calibration protocol differs from registration")
    if CAPS != [1, 2] or RETENTION != list(range(TEST + 1)):
        raise ValueError("dictionary caps or retention levels differ from the supported contrast")
    count = PROTOCOL["population"][f"{mode}_per_stratum"]
    return {
        "protocol_sha256": sha256(PROTOCOL_BYTES).hexdigest(),
        "mode": mode,
        "dictionary_caps": CAPS,
        "split": PARENT.data["split"],
        "anchor": PARENT.data["anchor"],
        "draws_per_invocation": PARENT.data["decision"]["draws"],
        "cells": {NULL: ["reference"], PLANT: [f"retained_{k}" for k in RETENTION]},
        "slots": [seeded_slot(PROTOCOL["protocol"], mode, stratum, i)
                  for stratum in PARENT.strata for i in range(count)],
    }


def world_cells(slot):
    frames = list(world_frames(slot, PARENT))
    if slot["stratum"] == NULL:
        yield "reference", encode_world(slot, frames)
        return
    second = PARENT.data["population"]["motifs"][1]
    reversed_labels = dict(zip(second, reversed(second)))
    changed = [[reversed_labels.get(label, label) for label in frame] for frame in frames[TRAIN + GUARD:]]
    for k in RETENTION:
        split = TRAIN + GUARD + k
        yield f"retained_{k}", encode_world(slot, frames[:split] + changed[k:])


def score_cell(directory, evaluator, slot, trace):
    directory.mkdir(parents=True)
    path = directory / "trace.cltr"
    path.write_bytes(trace)
    start = perf_counter_ns()
    receipt = score_receipt(evaluator, path, slot, PARENT)
    receipt.update(elapsed_ns=perf_counter_ns() - start, trace_sha256=sha256(trace).hexdigest())
    write_json(directory / "receipt.json", receipt)


def checked_cell(receipt, slot):
    if receipt["status"] != "exited" or receipt["returncode"] != 0 or receipt["stderr"]:
        raise ValueError("scorer did not exit successfully")
    elapsed = receipt["elapsed_ns"]
    if type(elapsed) is not int or elapsed < 0:
        raise ValueError("invalid elapsed time")
    rank = checked_rank(receipt["stdout"], slot, PARENT)
    row, = csv.DictReader(io.StringIO(receipt["stdout"]))
    if (row["code_id"], row["baseline_id"], row["time_unit"]) != (
            "categorical.frozen_two_motif.v1", "categorical.frozen_huffman.v1", "step"):
        raise ValueError("unexpected coding profile or time unit")
    boundaries = {"train_end": TRAIN - 1, "test_start": TRAIN + GUARD, "test_end": TRAIN + GUARD + TEST - 1}
    if any(int(row[f"{field}_{stamp}"]) != expected
           for field, expected in boundaries.items() for stamp in ("sequence", "work", "time")):
        raise ValueError("scorer realized different window boundaries")
    baseline = {key: int(row[f"baseline_{key}"]) for key in ("model_bits", "test_bits")}
    if min(baseline.values()) < 0:
        raise ValueError("invalid baseline cost")
    result = {
        "elapsed_ns": elapsed, "rank": rank, "rank_rejected": Fraction(*rank) <= RANK_CUTOFF,
        "absent_draws": int(row["draws_no_training_dictionary"]), "baseline": baseline,
    }
    pair_fields = ("model_bits", "test_header_bits", "placement_bits", "residual_bits", "test_bits",
                   "first_model_bits", "first_test_bits", "first_occurrences", "second_occurrences")
    gains = tuple(f"{kind}_gain_vs_{model}_bits" for kind in ("conditional", "charged")
                  for model in ("first", "baseline"))
    if row["reason"] == "no_training_dictionary":
        if any(row[key] for key in (*pair_fields, *gains)):
            raise ValueError("absent pair has recorded costs")
        return result | {"status": "no_pair", "charged_gain_vs_first_bits": 0}
    costs = {key: int(row[key]) for key in pair_fields}
    if min(costs.values()) < 0 or costs["model_bits"] <= costs["first_model_bits"]:
        raise ValueError("invalid coding counts")
    if costs["test_bits"] != sum(costs[key] for key in ("test_header_bits", "placement_bits", "residual_bits")):
        raise ValueError("pair test bits do not reconcile")
    recorded_gains = {key: int(row[key]) for key in gains}
    for model in ("first", "baseline"):
        reference = baseline if model == "baseline" else {key: costs[f"first_{key}"] for key in baseline}
        conditional = reference["test_bits"] - costs["test_bits"]
        charged = conditional + reference["model_bits"] - costs["model_bits"]
        if (recorded_gains[f"conditional_gain_vs_{model}_bits"],
                recorded_gains[f"charged_gain_vs_{model}_bits"]) != (conditional, charged):
            raise ValueError("gain does not reconcile with model and test costs")
    gain = recorded_gains["charged_gain_vs_first_bits"]
    status = "positive_gain" if gain > 0 else "negative_gain" if gain < 0 else "zero_gain"
    second_definition = costs["model_bits"] - costs["first_model_bits"]
    return result | costs | recorded_gains | {"status": status, "second_definition_bits": second_definition}


def audit_cell(directory, slot, expected):
    if not directory.exists():
        return {"status": "unstarted"}
    try:
        trace = (directory / "trace.cltr").read_bytes()
        receipt = (directory / "receipt.json").read_bytes()
        parsed = json.loads(receipt)
        trace_digest = sha256(trace).hexdigest()
        if trace != expected or parsed["trace_sha256"] != trace_digest:
            raise ValueError("trace or receipt digest differs from the registered cell")
        return checked_cell(parsed, slot) | {"trace_sha256": trace_digest, "receipt_sha256": sha256(receipt).hexdigest()}
    except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        return {"status": "unresolved", "reason": str(error)}


def summarize(worlds, cells):
    summary = {}
    for stratum, names in cells.items():
        grouped = [world["cells"] for world in worlds if world["stratum"] == stratum]
        summary[stratum] = {}
        for name in names:
            rows = [world[name] for world in grouped]
            counts = Counter(row["status"] for row in rows)
            gains = [row["charged_gain_vs_first_bits"] for row in rows if "rank" in row]
            times = [row["elapsed_ns"] for row in rows if "rank" in row]
            summary[stratum][name] = {
                "outcomes": {status: counts[status] for status in STATUSES},
                "rejected_by_rank": sum(row.get("rank_rejected", False) for row in rows),
                "charged_gain_min_median_max_bits": [min(gains), median(gains), max(gains)] if gains else None,
                "median_elapsed_ms": median(times) / 1e6 if times else None,
            }
    contrasts = {}
    for name in cells[PLANT]:
        if name == REFERENCE:
            continue
        pairs = [(row["cells"][REFERENCE], row["cells"][name]) for row in worlds if row["stratum"] == PLANT]
        differences = [target["charged_gain_vs_first_bits"] - ref["charged_gain_vs_first_bits"]
                       for ref, target in pairs if "rank" in ref and "rank" in target]
        contrasts[name] = {
            "from": REFERENCE,
            "status_transitions": dict(Counter(f"{ref['status']}->{target['status']}" for ref, target in pairs)),
            "complete_pairs": len(differences),
            "median_gain_change_bits": median(differences) if differences else None,
        }
    return {"cells": summary, "contrasts": contrasts}


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in ("smoke", "ablation"):
        raise ValueError("unexpected roster mode")
    expected = design(mode) | {"evaluator_sha256": sha256((output / "clab-eval").read_bytes()).hexdigest()}
    if manifest != expected:
        raise ValueError("archive differs from the registered roster or evaluator")
    worlds = [slot | {"cells": {name: audit_cell(output / slot["id"] / name, slot, trace)
                                 for name, trace in world_cells(slot)}} for slot in manifest["slots"]]
    return {"manifest": manifest, "worlds": worlds} | summarize(worlds, manifest["cells"])


def run(mode, evaluator, output):
    evaluator = evaluator.resolve(strict=True)
    manifest = design(mode) | {"evaluator_sha256": sha256(evaluator.read_bytes()).hexdigest()}
    output.mkdir()
    executable = shutil.copy2(evaluator, output / "clab-eval")
    if sha256(executable.read_bytes()).hexdigest() != manifest["evaluator_sha256"]:
        raise ValueError("evaluator changed while copying")
    write_json(output / "manifest.json", manifest)
    for slot in manifest["slots"]:
        for name, trace in world_cells(slot):
            score_cell(output / slot["id"] / name, executable, slot, trace)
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
    commands.add_parser("audit").add_argument("out", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            result = design("ablation")
        elif args.mode == "audit":
            result = audit(args.out)
        else:
            result = run(args.mode, args.eval, args.out)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
