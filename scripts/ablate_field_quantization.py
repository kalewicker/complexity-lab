"""Run the matched F14 field precision and coding-cost ablation."""
import argparse
from collections import Counter
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess

from calibrate_motifs import write_json
from cltr_fixture import META, chunk, header


PROTOCOL_DIR = Path(__file__).resolve().parents[1] / "protocols"
PROTOCOL_BYTES = (PROTOCOL_DIR / "E01-F14-field-quantization-ablation.json").read_bytes()
PARENT_BYTES = (PROTOCOL_DIR / "E01-F14-field-precision.json").read_bytes()
PROTOCOL, PARENT = json.loads(PROTOCOL_BYTES), json.loads(PARENT_BYTES)
FREQUENCIES = PARENT["field"]["frequencies"]
FAMILIES = ("raw", "uniform", "run_length", "periodic", "iid_enumerative")
STATUSES = ("collapsed", "within_tolerance", "ordered_outside_tolerance", "misordered", "unresolved", "unstarted")


def design(mode):
    if (sha256(PARENT_BYTES).hexdigest() != PROTOCOL["parent_protocol_sha256"]
            or PARENT["encoding"]["range"] != [0, 1]):
        raise ValueError("parent field protocol differs from registration")
    if PROTOCOL["grid_sites"]["ablation"] != PARENT["field"]["grid_sites"]:
        raise ValueError("ablation grid differs from the parent grid")
    cells = []
    for sites in PROTOCOL["grid_sites"][mode]:
        for amplitude in PROTOCOL["amplitudes"]:
            for placement in PROTOCOL["origin_placements"]:
                group = f"n{sites}-a{amplitude[0]}_{amplitude[1]}-{placement}"
                for bits in PROTOCOL["bits"]:
                    cells.append({"id": f"{group}-b{bits}", "group": group, "sites": sites,
                                  "amplitude": amplitude, "placement": placement, "bits": bits})
    return {"mode": mode, "protocol_sha256": sha256(PROTOCOL_BYTES).hexdigest(), "cells": cells}


def native_field(cell, frequency):
    sites = cell["sites"]
    amplitude = Fraction(*cell["amplitude"])
    start = Fraction(*PROTOCOL["origin"]) - amplitude * Fraction(*PROTOCOL["origin_placements"][cell["placement"]])
    phases = (i * frequency % sites for i in range(sites))
    return [start + amplitude * Fraction(2 * min(phase, sites - phase), sites) for phase in phases]


def lag_correlation(values, lag):
    n = len(values)
    mean_term = sum(values) ** 2
    variance = n * sum(x * x for x in values) - mean_term
    if not variance:
        return None
    products = sum(x * y for x, y in zip(values, values[lag:] + values[:lag]))
    return (n * products - mean_term) / variance


def invoke(executable, *args, input_text=None):
    try:
        result = subprocess.run([executable, *args], input=input_text, text=True, capture_output=True,
                                timeout=PROTOCOL["timeout_seconds_per_subprocess"])
        return {"exit": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"exit": None, "error": str(error)}


def checked_output(receipt):
    if receipt["exit"] != 0 or receipt["stderr"]:
        raise ValueError("subprocess did not produce a clean result")
    return receipt["stdout"]


def checked_projection(receipt, native, bits):
    counts, *rows = checked_output(receipt).splitlines()
    if counts != "0 0 0 0" or len(rows) != len(native):
        raise ValueError("projection lost samples or recorded clipping")
    bins = 1 << bits
    labels, midpoint_errors = [], []
    for row, value in zip(rows, native):
        label_text, midpoint_text = row.split()
        label = int(label_text)
        midpoint = Fraction(midpoint_text)
        if label != min(int(value * bins), bins - 1) or midpoint != Fraction(2 * label + 1, 2 * bins):
            raise ValueError("quantizer disagrees with the registered bins or midpoint")
        labels.append(label)
        midpoint_errors.append(abs(value - midpoint))
    maximum_error = max(midpoint_errors)
    if maximum_error > Fraction(1, 2 * bins):
        raise ValueError("reconstruction exceeded the half-bin bound")
    return labels, maximum_error


def encode_pair(cell, projections):
    data = bytearray(header(META | {"run_id": cell["id"], "exact": False}))
    for i, (labels, _) in enumerate(projections):
        data.extend(chunk(1, i, i, i, struct.pack(f"<{len(labels)}I", *labels)))
    end = len(projections)
    data.extend(chunk(0, end, end - 1, end - 1))
    return bytes(data)


def checked_costs(receipt, cell):
    rows = list(csv.DictReader(io.StringIO(checked_output(receipt))))
    if len(rows) != len(FAMILIES) * len(FREQUENCIES):
        raise ValueError("incomplete set of baseline comparisons")
    for i in range(len(FREQUENCIES)):
        start = i * len(FAMILIES)
        costs, selected = {}, []
        for family, row in zip(FAMILIES, rows[start:start+len(FAMILIES)]):
            if (None in row or None in row.values()
                    or (row["run_id"], row["sequence"], row["work"], row["encoding"], row["exact"],
                        row["symbol_count"], row["code_id"], row["family_bits"], row["comparison_status"],
                        row["status"]) != (cell["id"], str(i), str(i), META["encoding"], "false", str(cell["sites"]),
                                           f"categorical.{family}.v1", "3", "valid", "valid")):
                raise ValueError("comparison row identity or status differs from the registered cell")
            parts = [int(row[key]) for key in ("header_bits", "model_bits", "data_bits")]
            costs[family] = int(row["total_bits"])
            if min(parts) < 0 or costs[family] != sum(parts):
                raise ValueError("invalid baseline bit accounting")
            if row["selected"] == "true":
                selected.append(family)
            elif row["selected"] != "false":
                raise ValueError("invalid selected flag")
        winner = min(costs, key=costs.get)
        if selected != [winner]:
            raise ValueError("minimum code or tie break differs from reported selection")
        yield {"selected_family": winner, "total_bits": costs[winner], "family_cost_bits": costs}


def score_pair(cell, directory, projector, evaluator):
    directory.mkdir()
    fields = [native_field(cell, frequency) for frequency in FREQUENCIES]
    receipts = []
    for values in fields:
        values_text = " ".join(format(float(value), ".17g") for value in values)
        receipts.append(invoke(projector, input_text=f"{cell['bits']}\n{values_text}\n"))
    receipt = {"projection": receipts}
    try:
        projections = [checked_projection(row, values, cell["bits"]) for row, values in zip(receipts, fields)]
        trace = encode_pair(cell, projections)
        path = directory / "pair.cltr"
        path.write_bytes(trace)
        receipt["trace_sha256"] = sha256(trace).hexdigest()
        receipt["costs"] = invoke(evaluator, "--categorical-compare", path)
    except (OSError, ValueError, TypeError) as error:
        receipt["error"] = str(error)
    write_json(directory / "receipt.json", receipt)


def audit_pair(cell, directory):
    if not directory.exists():
        return {"status": "unstarted"}
    try:
        receipt_bytes = (directory / "receipt.json").read_bytes()
        receipt = json.loads(receipt_bytes)
        if "error" in receipt:
            raise ValueError(receipt["error"])
        fields = [native_field(cell, frequency) for frequency in FREQUENCIES]
        if len(receipt["projection"]) != len(fields):
            raise ValueError("projection receipt does not contain the registered pair")
        projections = [checked_projection(row, native, cell["bits"])
                       for row, native in zip(receipt["projection"], fields)]
        trace = (directory / "pair.cltr").read_bytes()
        digest = sha256(trace).hexdigest()
        if digest != receipt["trace_sha256"] or trace != encode_pair(cell, projections):
            raise ValueError("trace differs from the registered projection")
        low, high = (Counter(labels) for labels, _ in projections)
        if low != high:
            raise ValueError("projected fields must have matched histograms")
        lag = Fraction(*PARENT["field"]["physical_autocorrelation_lag"]) * cell["sites"]
        if lag.denominator != 1:
            raise ValueError("physical lag does not align with this grid")
        parent_gate = PARENT["decision"]
        native_tolerance = Fraction(str(parent_gate["native_autocorrelation_max_absolute_error"]))
        tolerance = Fraction(str(parent_gate["reconstructed_autocorrelation_max_absolute_error"]))
        costs = list(checked_costs(receipt["costs"], cell))
        analytic = [Fraction(str(x)) for x in PARENT["field"]["analytic_lag_correlations"]]
        native_lags = [lag_correlation(field, int(lag)) for field in fields]
        if any(actual is None or abs(actual - expected) > native_tolerance
               for actual, expected in zip(native_lags, analytic)):
            raise ValueError("native field failed the parent correlation check")
        quantized_lags = [lag_correlation(list(map(Fraction, labels)), int(lag)) for labels, _ in projections]
        errors = [None if actual is None else abs(actual - expected)
                  for actual, expected in zip(quantized_lags, analytic)]
        if len(low) == 1:
            status = "collapsed"
        elif quantized_lags[0] <= quantized_lags[1]:
            status = "misordered"
        elif max(errors) > tolerance:
            status = "ordered_outside_tolerance"
        else:
            status = "within_tolerance"
        return {
            "status": status, "distinct_bins": len(low), "trace_sha256": digest,
            "receipt_sha256": sha256(receipt_bytes).hexdigest(),
            "fields": [cost | {"frequency": frequency, "native_lag": float(native_lag),
                               "projected_lag": None if projected is None else float(projected),
                               "absolute_correlation_error": None if error is None else float(error),
                               "maximum_reconstruction_error": float(projection[1])}
                       for cost, frequency, native_lag, projected, error, projection in
                       zip(costs, FREQUENCIES, native_lags, quantized_lags, errors, projections)],
        }
    except (OSError, KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError) as error:
        return {"status": "unresolved", "reason": str(error)}


def summarize(outcomes):
    refs = {cell["group"]: cell for cell in outcomes if cell["bits"] == PROTOCOL["reference_bits"]}
    for cell in outcomes:
        reference = refs[cell["group"]]
        cell["status_at_reference"] = reference["status"]
        if "fields" in cell and "fields" in reference:
            cell["cost_change_from_reference_bits"] = [
                field["total_bits"] - ref["total_bits"] for field, ref in zip(cell["fields"], reference["fields"])]
    summary = {}
    for bits in PROTOCOL["bits"]:
        cells = [cell for cell in outcomes if cell["bits"] == bits]
        counts = Counter(cell["status"] for cell in cells)
        transitions = Counter(f"{cell['status_at_reference']}->{cell['status']}" for cell in cells)
        summary[str(bits)] = {"outcomes": {status: counts[status] for status in STATUSES},
                              "transitions_from_reference": dict(transitions)}
    return summary


def archive_manifest(mode, projector, evaluator):
    return design(mode) | {"projector_sha256": sha256(projector.read_bytes()).hexdigest(),
                           "evaluator_sha256": sha256(evaluator.read_bytes()).hexdigest()}


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in ("smoke", "ablation") or manifest != archive_manifest(
            mode, output / "clab-project-field", output / "clab-eval"):
        raise ValueError("archive differs from the registered roster or executable digests")
    outcomes = [cell | audit_pair(cell, output / cell["id"]) for cell in manifest["cells"]]
    return {"manifest": manifest, "outcomes": outcomes, "by_bits": summarize(outcomes)}


def run(mode, projector, evaluator, output):
    manifest = archive_manifest(mode, projector, evaluator)
    output.mkdir()
    projector = shutil.copy2(projector, output / "clab-project-field")
    evaluator = shutil.copy2(evaluator, output / "clab-eval")
    if manifest != archive_manifest(mode, projector, evaluator):
        raise ValueError("executables changed while copying")
    write_json(output / "manifest.json", manifest)
    for cell in manifest["cells"]:
        score_pair(cell, output / cell["id"], projector, evaluator)
    report = audit(output)
    write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("plan")
    for mode in ("smoke", "ablation"):
        command = commands.add_parser(mode)
        command.add_argument("--projector", type=Path, required=True)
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
            result = run(args.mode, args.projector, args.eval, args.out)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
