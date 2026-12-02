"""Compare F21 history keys while scoring the original fine-label targets."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from math import fsum, log2
from pathlib import Path
from statistics import median

from calibrate_context_gain import DECISION, encode_world
from check_context_cardinality import PROTOCOL_BYTES as PARENT_BYTES
from check_context_cardinality import design, digest, world_labels


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL_BYTES = (ROOT / "protocols/E01-F21-history-pooling.json").read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
LEDGER = ROOT / "docs/evidence/E01-F21-context-cardinality-v1-cells.jsonl"
PROJECTIONS = {"raw": lambda label: label, "signal_bit": lambda label: label % 2,
               "alias_bit": lambda label: (label // 2) % 2}
MINIMUM_GAIN = Fraction(*DECISION["minimum_gain_bits_per_symbol"])


def registered_cells(mode):
    if PROTOCOL["parent_protocol_sha256"] != digest(PARENT_BYTES) or PROTOCOL["views"].keys() != PROJECTIONS.keys():
        raise ValueError("input protocol or history views differ from registration")
    manifest = design(mode)
    cells = {str(a): manifest["cells"][str(a)] for a in PROTOCOL["alphabet_sizes"]}
    if any(window["horizon"] != 1 or window["depth"] != 2 for window in cells.values()):
        raise ValueError("diagnosis requires depth-two, one-step forecasts")
    return manifest, cells


def archive_rows(mode, smoke_archive, manifest):
    if mode == "development":
        source = LEDGER.read_bytes()
        if digest(source) != PROTOCOL["development_ledger_sha256"]:
            raise ValueError("development ledger differs from registration")
        rows = [json.loads(line) for line in source.splitlines()]
    else:
        source = (smoke_archive / "report.json").read_bytes()
        if digest(source) != PROTOCOL["smoke_report_sha256"]:
            raise ValueError("smoke report differs from registration")
        report = json.loads(source)
        if any(report["manifest"][key] != value for key, value in manifest.items()):
            raise ValueError("smoke report differs from the parent roster")
        rows = []
        for world in report["worlds"]:
            slot = {key: world[key] for key in ("id", "stratum", "seed", "alias_seed")}
            rows.extend(slot | {"alphabet": int(a)} | outcome for a, outcome in world["cells"].items())
    indexed = {(row["id"], str(row["alphabet"])): row for row in rows}
    expected = {(slot["id"], a) for slot in manifest["slots"] for a in manifest["cells"]}
    if len(indexed) != len(rows) or indexed.keys() != expected:
        raise ValueError("parent input differs from the registered cell roster")
    return indexed, digest(source)


def context_loss(training, heldout, window, project):
    # Change context keys only. Each fit estimates a distribution on the original labels.
    keys = list(map(project, training))
    counts = defaultdict(Counter)
    for index, target in enumerate(training):
        for length in range(1, min(index, window["depth"]) + 1):
            counts[tuple(keys[index - length:index])][target] += 1
    required = PROTOCOL["forecast"]["minimum_context_count"]
    supported = {key: (histogram, size) for key, histogram in counts.items()
                 if (size := sum(histogram.values())) >= required}
    supported[()] = (Counter(training), len(training))
    keys = list(map(project, heldout))
    alpha = float(Fraction(*PROTOCOL["forecast"]["pseudocount_per_target_label"]))
    used_depths = [0] * (window["depth"] + 1)
    losses = []
    for index in range(7 + window["horizon"], len(heldout)):
        key = next(key for length in range(window["depth"], -1, -1)
                   if (key := tuple(keys[index - length:index])) in supported)
        used_depths[len(key)] += 1
        histogram, size = supported[key]
        losses.append(log2((size + window["alphabet"] * alpha) / (histogram[heldout[index]] + alpha)))
    return {"loss_bits": fsum(losses), "used_depths": used_depths, "supported_contexts": len(supported) - 1}


def diagnose_pair(slot, labels, window, source, target_count):
    output = slot | {"alphabet": window["alphabet"]}
    try:
        if any(source[key] != value for key, value in slot.items()):
            raise ValueError("archived row differs from the registered seed")
        trace_digest = digest(encode_world(slot, labels))
        if trace_digest != source["trace_sha256"]:
            raise ValueError("regenerated trace differs from the source row")
        gain = float(Fraction(source["gain_bits_per_symbol"]))
        training = labels[:window["train"]]
        heldout = labels[window["train"] + window["guard"]:]
        views = {key: context_loss(training, heldout, window, project) for key, project in PROJECTIONS.items()}
        raw = views["raw"]
        if raw["used_depths"] != source["used_depths"] or raw["supported_contexts"] != source["supported_contexts"]:
            raise ValueError("raw support differs from the source row")
        for view in views.values():
            if sum(view["used_depths"]) != target_count:
                raise ValueError("view scored a different number of targets")
            improvement = (raw["loss_bits"] - view["loss_bits"]) / target_count
            view.update(gain_change_from_raw=improvement, gain_bits_per_target=gain + improvement,
                        gain_at_least_parent_cutoff=gain + improvement >= MINIMUM_GAIN)
        return output | {"status": "verified", "source_call": source["status"],
                         "source_baseline": source["baseline"], "trace_sha256": trace_digest, "views": views}
    except (KeyError, ValueError, TypeError, ZeroDivisionError) as error:
        return output | {"status": "unresolved", "reason": str(error)}


def summarize(rows):
    result = {}
    groups = sorted({(row["stratum"], row["alphabet"]) for row in rows})
    for stratum, alphabet in groups:
        group = [row for row in rows if (row["stratum"], row["alphabet"]) == (stratum, alphabet)]
        verified = [row["views"] for row in group if row["status"] == "verified"]
        views = {}
        for key in PROJECTIONS:
            view = [item[key] for item in verified]
            views[key] = {
                "gain_at_least_parent_cutoff": sum(item["gain_at_least_parent_cutoff"] for item in view),
                "median_gain_bits_per_target": median(item["gain_bits_per_target"] for item in view) if view else None,
                "median_gain_change_from_raw": median(item["gain_change_from_raw"] for item in view) if view else None,
                "used_depths": [sum(item["used_depths"][d] for item in view) for d in range(3)],
            }
        result.setdefault(stratum, {})[str(alphabet)] = {
            "planned": len(group), "verified": len(verified), "unresolved": len(group) - len(verified), "views": views,
        }
    return result


def diagnose(mode, smoke_archive):
    manifest, cells = registered_cells(mode)
    source, source_sha = archive_rows(mode, smoke_archive, manifest)
    count = manifest["matched_targets"]["count"]
    rows = [diagnose_pair(slot, labels, cells[a], source[slot["id"], a], count)
            for slot in manifest["slots"] for a, labels in world_labels(slot, cells)]
    return {"protocol_sha256": digest(PROTOCOL_BYTES), "source_sha256": source_sha, "mode": mode,
            "matched_targets": manifest["matched_targets"], "pairs": rows, "by_alphabet": summarize(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("plan")
    commands.add_parser("development")
    commands.add_parser("smoke").add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            manifest, cells = registered_cells("development")
            result = {"pairs": len(manifest["slots"]) * len(cells), "cells": cells, "views": PROTOCOL["views"],
                      "matched_targets": manifest["matched_targets"]}
        else:
            result = diagnose(args.mode, getattr(args, "archive", None))
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
