"""Run and audit the fixed binary predictive-gain calibration."""

import argparse
from fractions import Fraction
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
import shutil
import struct
import subprocess

from calibrate_context_states import checked_state_row
from calibrate_motifs import FrameRandom, rejection_ceiling, upper_bound_millionths, write_json
from cltr_fixture import META, chunk, header


PROTOCOL_BYTES = (Path(__file__).resolve().parents[1] /
                  "protocols/E01-T09-context-gain-calibration.json").read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
WINDOW, POPULATION, DECISION = (PROTOCOL[key] for key in ("window", "population", "decision"))
NULLS = POPULATION["null_strata"]
PLANT = POPULATION["plant_stratum"]
STRATA = [*NULLS, PLANT]
THRESHOLD = PROTOCOL["state_js_millibits"]


def roster(mode):
    for stratum in STRATA:
        for i in range(POPULATION[f"{mode}_per_stratum"]):
            namespace = f"{PROTOCOL['protocol']}\n{mode}\n{stratum}\n{i}\n"
            yield {"id": f"{stratum}-{i:03}", "stratum": stratum, "seed": sha256(namespace.encode()).hexdigest()}


def binary_labels(slot, size):
    rng = FrameRandom(slot["seed"])
    stratum = slot["stratum"]
    if stratum == "iid":
        labels = [rng.below(2) for _ in range(size)]
    elif stratum == "periodic":
        phase, complement = rng.below(4), rng.below(2)
        labels = [int((phase + i) % 4 == 3) ^ complement for i in range(size)]
    else:
        labels = [rng.below(2)]
        if stratum == PLANT:
            labels.append(rng.below(2))
        while len(labels) < size:
            if stratum == "sticky":
                label = labels[-1] ^ (rng.below(8) == 0)
            else:
                numerator = (1, 5, 7, 3)[2 * labels[-2] + labels[-1]]
                label = int(rng.below(8) < numerator)
            labels.append(label)
    return labels


def encode_world(slot, labels):
    data = bytearray(header(META | {"run_id": slot["id"]}))
    for i, label in enumerate(labels):
        data.extend(chunk(1, i, i, i, struct.pack("<I", label)))
    data.extend(chunk(0, len(labels), len(labels) - 1, len(labels) - 1))
    return data


def world_trace(slot):
    size = WINDOW["train"] + WINDOW["guard"] + WINDOW["test"]
    return encode_world(slot, binary_labels(slot, size))


def call(row):
    simple = {name: float(row[f"{name}_bits"]) for name in ("iid", "persistence", "periodic")}
    context = float(row["context_bits"])
    if any(not isfinite(loss) or loss < 0 for loss in (*simple.values(), context)):
        raise ValueError("invalid prediction losses")
    best = min(simple, key=simple.get)
    scored, known, unknown = (int(row[key]) for key in ("scored_symbols", "known_targets", "unknown_targets"))
    gain = Fraction(row["gain_bits_per_symbol"])
    if row["simple_baseline"] != best or not isclose(
            (simple[best] - context) / scored, float(gain), rel_tol=0, abs_tol=1e-12):
        raise ValueError("prediction gain or baseline disagrees with losses")
    excess = None
    if known:
        baseline_entropy = float(row["simple_entropy_bits"])
        excess = Fraction(row["excess_entropy_bits"])
        if (not 0 <= baseline_entropy <= 1 + 1e-12 or best == "iid" and baseline_entropy != 0
                or excess < 0 or not isclose(max(0, float(row["known_state_entropy_bits"]) - baseline_entropy),
                                             float(excess), rel_tol=0, abs_tol=1e-12)):
            raise ValueError("adjustment disagrees with reported entropies")
    elif row["simple_entropy_bits"] or row["excess_entropy_bits"]:
        raise ValueError("adjusted entropy requires known assignments")
    uncovered = Fraction(unknown, scored) > Fraction(*DECISION["maximum_unknown_fraction"])
    if uncovered or excess is None:
        status = "unresolved"
    else:
        positive = (gain >= Fraction(*DECISION["minimum_gain_bits_per_symbol"])
                    and excess >= Fraction(*DECISION["minimum_excess_entropy_bits"]))
        status = "positive" if positive else "negative"
    result = {"status": status, "baseline": best, "gain_bits_per_symbol": row["gain_bits_per_symbol"],
              "excess_entropy_bits": row["excess_entropy_bits"], "unknown_targets": unknown}
    if status == "unresolved":
        result["reason"] = "insufficient known-target coverage"
    return result


def audit_world(directory, slot):
    if not directory.exists():
        return {"status": "unstarted"}
    try:
        receipt = json.loads((directory / "receipt.json").read_bytes())
        trace = (directory / "trace.cltr").read_bytes()
        if sha256(trace).hexdigest() != receipt["trace_sha256"] or trace != world_trace(slot):
            raise ValueError("trace differs from registered generator")
        row, _ = checked_state_row(receipt, slot, THRESHOLD, PROTOCOL)
        return call(row)
    except (OSError, KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError) as error:
        return {"status": "unresolved", "reason": str(error)}


def validation_counts():
    n = POPULATION["validation_per_stratum"]
    tail = Fraction(*DECISION["family_error"]) / len(STRATA)
    null_ceiling = rejection_ceiling(n, Fraction(*DECISION["maximum_false_positive_rate"]), tail)
    plant_floor = n - rejection_ceiling(n, 1 - Fraction(*DECISION["minimum_sensitivity"]), tail)
    if (null_ceiling, plant_floor) != (DECISION["maximum_possible_false_positives_per_stratum"],
                                      DECISION["minimum_detected_plants"]):
        raise ValueError("registered count gates disagree with exact bounds")
    return n, tail, null_ceiling, plant_floor


def manifest_for(mode, executable):
    return {"protocol_sha256": sha256(PROTOCOL_BYTES).hexdigest(), "mode": mode, "slots": list(roster(mode)),
            "evaluator_sha256": sha256(executable.read_bytes()).hexdigest()}


def audit(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    mode = manifest["mode"]
    if mode not in ("smoke", "validation") or manifest != manifest_for(mode, output / "clab-eval"):
        raise ValueError("archive differs from registered manifest or evaluator")
    outcomes = [slot | audit_world(output / slot["id"], slot) for slot in manifest["slots"]]
    summaries = {}
    for stratum in STRATA:
        statuses = [row["status"] for row in outcomes if row["stratum"] == stratum]
        summaries[stratum] = {status: statuses.count(status)
                              for status in ("positive", "negative", "unresolved", "unstarted")}
    result = {"manifest": manifest, "outcomes": outcomes, "strata": summaries}
    if mode == "validation":
        n, tail, ceiling, floor = validation_counts()
        possible = {s: n - summaries[s]["negative"] for s in NULLS}
        detected = summaries[PLANT]["positive"]
        result["decision"] = {
            "possible_false_positives": possible,
            "false_positive_upper_millionths": {s: upper_bound_millionths(n, v, tail) for s, v in possible.items()},
            "detected_plants": detected,
            "sensitivity_lower_millionths": 10**6 - upper_bound_millionths(n, n - detected, tail),
            "pass": all(value <= ceiling for value in possible.values()) and detected >= floor,
        }
    return result


def score_receipt(executable, trace, window):
    args = [window[key] for key in ("train", "guard", "test", "site", "alphabet", "depth", "horizon")]
    command = [executable, "--categorical-context-adjustment", *map(str, (*args, THRESHOLD)), trace]
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=PROTOCOL["execution"]["timeout_seconds_per_score"])
        return {"exit": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"exit": None, "error": str(error)}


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
        directory = output / slot["id"]
        directory.mkdir()
        trace = directory / "trace.cltr"
        data = world_trace(slot)
        trace.write_bytes(data)
        receipt = score_receipt(executable, trace, WINDOW)
        write_json(directory / "receipt.json", receipt | {"trace_sha256": sha256(data).hexdigest()})
    report = audit(output)
    write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("plan")
    for mode in ("smoke", "validation"):
        command = commands.add_parser(mode)
        command.add_argument("--eval", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
    commands.add_parser("audit").add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            n, tail, ceiling, floor = validation_counts()
            result = {"protocol": PROTOCOL["protocol"], "worlds_per_stratum": n, "tail_error_per_bound": str(tail),
                      "maximum_possible_false_positives_per_stratum": ceiling, "minimum_detected_plants": floor}
        elif args.mode == "audit":
            result = audit(args.archive)
        else:
            result = run_panel(args.mode, args.eval, args.out)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
