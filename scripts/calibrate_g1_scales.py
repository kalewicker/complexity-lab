"""Run and reconstruct categorical motif development calibrations for G1."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil

from audit_repetition_support import check_nominee, gamma_bits, read_frames, validate_layout
from calibrate_motifs import FrameRandom, evaluator_receipt, rejection_ceiling, upper_bound_millionths, write_json
from check_extractor_history import compact
from repetition_growth import SCORERS, beats, costs, fixture_layout, matched_traces, supported_definition


ROOT = Path(__file__).resolve().parents[1] / "protocols"
PROTOCOL = ROOT / "E01-G1-categorical-scale-calibration.json"
CONDITIONS = ("early", "repeat", "diversify")


def digest(data):
    return sha256(data).hexdigest()


def design(protocol_path=PROTOCOL):
    protocol_bytes = protocol_path.read_bytes()
    registered = json.loads(protocol_bytes)
    inputs = {}
    for key, item in registered["inputs"].items():
        source = (ROOT / item["file"]).read_bytes()
        if digest(source) != item["sha256"]:
            raise ValueError(f"registered {key} digest differs")
        inputs[key] = json.loads(source)
    core = inputs["candidate"]["core_score"]
    parent = inputs["parent"]
    gates = registered["decision"]
    size = registered["population"]["matched_groups_per_scale"]
    proposed_scales = {scale["name"]: scale for scale in core["scales"]}
    selected_scales = registered["scales"]
    overrides = registered.get("scale_overrides", {})
    if (not selected_scales or len(set(selected_scales)) != len(selected_scales)
            or not set(selected_scales) <= proposed_scales.keys()
            or not overrides.keys() <= set(selected_scales)
            or core["entry_points"] != SCORERS
            or tuple(parent["population"]["conditions"]) != CONDITIONS
            or tuple(registered["population"]["conditions"]) != CONDITIONS
            or size < inputs["candidate"]["blind_criteria"]["calibration_before_blind"]["minimum_fresh_null_and_plant_groups_each_per_scale"]):
        raise ValueError("calibration disagrees with the candidate profile")
    scales = {name: proposed_scales[name] | overrides.get(name, {}) for name in selected_scales}
    tail = Fraction(*gates["simultaneous_error"]) / (2 * len(scales))
    if "tail_error_per_bound" in gates:
        override_tail = Fraction(*gates["tail_error_per_bound"])
        if not 0 < override_tail <= tail:
            raise ValueError("per-bound error exceeds the registered simultaneous budget")
        tail = override_tail
    for name, scale in scales.items():
        if (scale["name"] != name or scale["slots"] * (len(parent["population"]["labels"]) + 1) != scale["sites"]
                or scale["slots"] - scale["first_motif_slots"] != 2):
            raise ValueError(f"incorrect observation or probe budget at {name}")
    plan = {
        "protocol": registered["protocol"], "protocol_sha256": digest(protocol_bytes),
        "scales": list(scales.values()), "groups_per_scale": size, "tail_error_per_bound": str(tail),
        "reserved_scores": len(scales) * size * len(CONDITIONS) * len(SCORERS),
        "maximum_possible_false_supports": rejection_ceiling(size, Fraction(*gates["maximum_false_support_rate"]), tail),
        "minimum_plant_detections": size - rejection_ceiling(size, 1 - Fraction(*gates["minimum_plant_sensitivity"]), tail),
    }
    if "minimum_passing_ordering_groups" in gates:
        required = gates["minimum_passing_ordering_groups"]
        if not 0 < required <= size:
            raise ValueError("invalid number of required ordering groups")
        plan["minimum_passing_ordering_groups"] = required
    return registered, parent, core, scales, plan


def score(directory, run_id, trace, core, split, executable, timeout):
    trace_path = directory / f"{run_id}.cltr"
    trace_digest = digest(trace)
    if executable:
        trace_path.write_bytes(trace)
        for name, flag in SCORERS.items():
            receipt = evaluator_receipt([str(executable), flag, *map(str, split), str(trace_path)], timeout)
            write_json(trace_path.with_suffix(f".{name}.json"), receipt | {"trace_sha256": trace_digest})
    if trace_path.read_bytes() != trace:
        raise ValueError("trace differs from registered fixture bytes")
    results = {}
    for name in SCORERS:
        receipt_path = trace_path.with_suffix(f".{name}.json")
        receipt = json.loads(receipt_path.read_bytes())
        if (receipt["status"] != "exited" or receipt["returncode"] != 0
                or receipt["trace_sha256"] != trace_digest):
            raise ValueError(f"{name} score did not resolve")
        row, = csv.DictReader(io.StringIO(receipt["stdout"]))
        split_fields = ("train_snapshots", "guard_snapshots", "test_snapshots", "sites")
        seen_fields = ("train_seen", "guard_seen", "test_seen")
        if (None in row or None in row.values() or row["status"] != "valid" or row["run_id"] != run_id
                or row["code_id"] != core["code_ids"][name] or row["encoding"] != "categorical-u32"
                or row["exact"] != "true" or tuple(int(row[field]) for field in split_fields) != split
                or tuple(int(row[field]) for field in seen_fields) != split[:3]):
            raise ValueError(f"{name} score does not bind to the exact fixture split")
        results[name] = row
    return results


def assess(scores, frames, condition, a, varied, split, cutoff):
    train, guard, test, _ = split
    selected, bits = supported_definition(scores)
    heldout_model = selected
    second, tail = None, None
    if selected == "pair":
        checked = check_nominee(frames, scores["pair"], varied, a, a[::-1], train, guard, test)
        second = checked["nominee"]
        tail = checked["a_only_excluded_tail"]
        if Fraction(tail) > cutoff:
            first = scores["single"]
            eligible = first["model_bits"] and beats(costs(first), costs(first, "baseline_"))
            selected, bits = ("single", costs(first)[0]) if eligible else ("none", 0)
    # A full six-label motif containing a separator has at most one occurrence.
    # Any full-width order other than A can occur only in the two varied slots.
    anchor_model_bits = 32 * len(a) + gamma_bits(len(a))
    occurrences = (len(frames[0]) - len(varied)) * test
    single_anchor = (selected == "single" and bits == anchor_model_bits
                     and int(scores["single"]["occurrences"]) == occurrences
                     and occurrences > max(1, len(varied) * test))
    return {"status": "complete", "heldout_model": heldout_model, "selected": selected, "definition_bits": bits,
            "anchor_only": single_anchor, "second_nominee": list(second) if second else None, "tail": tail,
            "plant_detected": condition == "diversify" and selected == "pair" and second == a[::-1]}


def visit(directory, slot, protocol, core, executable):
    if executable:
        directory.mkdir()
    population = protocol["population"]
    split = tuple(protocol["split"][key] for key in ("train", "guard", "test", "sites"))
    shape = (sum(split[:3]), population["slots"], len(population["labels"]))
    fixtures = matched_traces(slot["seed"], slot["id"], protocol)
    decoded = {}
    results = {}
    for condition, trace in fixtures.items():
        run_id = f"{slot['id']}-{condition}"
        try:
            scores = score(directory, run_id, trace, core, split, executable,
                           protocol["execution"]["timeout_seconds_per_score"])
            frames = tuple(read_frames(directory, run_id, digest(trace), shape))
            decoded[condition] = scores, frames
        except (OSError, KeyError, TypeError, ValueError) as error:
            started = (directory / f"{run_id}.cltr").exists()
            results[condition] = {"status": "unresolved" if started or executable else "unstarted",
                                  "trace_sha256": digest(trace), "reason": str(error) if started or executable else "no trace"}
    labels, known = fixture_layout(FrameRandom(slot["seed"]), population)
    a = tuple(labels)
    probe_slots = tuple(i for i in range(population["slots"]) if i not in known)
    if len(probe_slots) != 2:
        raise ValueError("fixture does not reserve two probe slots")
    for condition, (scores, frames) in decoded.items():
        try:
            validate_layout(frames, condition, a, a[::-1], probe_slots, population["labels"],
                            population["separator_start"], exclude_reverse=False)
            varied = () if condition == "repeat" else probe_slots
            item = assess(scores, frames, condition, a, varied, split,
                          Fraction(*protocol["decision"]["tail_cutoff"]))
        except (KeyError, TypeError, ValueError) as error:
            item = {"status": "unresolved", "reason": str(error)}
        results[condition] = item | {"trace_sha256": digest(fixtures[condition])}
    early, repeat, plant = (results[name] for name in CONDITIONS)
    gain = plant["definition_bits"] - early["definition_bits"] if early.get("anchor_only") and plant["status"] == "complete" else 0
    repetition = (gain > 0 and repeat["status"] == "complete"
                  and 10 * abs(repeat["definition_bits"] - early["definition_bits"]) <= gain)
    return slot | {"conditions": results, "growth_ordering": gain > 0, "repetition_ordering": repetition}


def summarize(rows, n, plan, mode):
    early = [row["conditions"]["early"] for row in rows]
    plants = [row["conditions"]["diversify"] for row in rows]
    possible = sum(row["status"] != "complete" or row["selected"] == "pair" for row in early)
    detected = sum(row.get("plant_detected", False) for row in plants)
    counts = Counter(item["status"] for row in rows for item in row["conditions"].values())
    result = {"groups": n, "conditions": dict(counts), "possible_false_supports": possible, "plant_detections": detected,
              "gain_only_nulls": sum(row.get("heldout_model") == "pair" for row in early),
              "growth_orderings": sum(row["growth_ordering"] for row in rows),
              "repetition_orderings": sum(row["repetition_ordering"] for row in rows)}
    if mode == "run":
        tail = Fraction(plan["tail_error_per_bound"])
        result.update(false_support_upper_millionths=upper_bound_millionths(n, possible, tail),
                      plant_sensitivity_lower_millionths=10**6 - upper_bound_millionths(n, n - detected, tail),
                      passed=possible <= plan["maximum_possible_false_supports"] and detected >= plan["minimum_plant_detections"])
        if "minimum_passing_ordering_groups" in plan:
            both = sum(row["growth_ordering"] and row["repetition_ordering"] for row in rows)
            result.update(passing_ordering_groups=both,
                          passed=result["passed"] and both >= plan["minimum_passing_ordering_groups"])
    else:
        result["passed"] = counts["complete"] == n * len(CONDITIONS)
    return result


def run(mode, output, source=None, *, protocol_path=PROTOCOL):
    registered, parent, core, scales, plan = design(protocol_path)
    key = "smoke_groups_per_scale" if mode == "smoke" else "matched_groups_per_scale"
    size = registered["population"][key]
    slots = [{"scale": name, "id": f"{name}-{i:03}",
              "seed": digest(f"{registered['protocol']}\n{mode}\n{name}\n{i}\n".encode())}
             for name in scales for i in range(size)]
    executable = (output / "clab-eval").resolve()
    if source:
        output.mkdir()
        shutil.copy2(source, executable)
    manifest = {"mode": mode, "design": plan, "slots": slots, "evaluator_sha256": digest(executable.read_bytes())}
    manifest_path = output / "manifest.json"
    if source:
        write_json(manifest_path, manifest)
    elif json.loads(manifest_path.read_bytes()) != manifest:
        raise ValueError("archive manifest differs from registration")

    def evaluate(slot):
        scale = scales[slot["scale"]]
        population = parent["population"] | {"slots": scale["slots"], "early_motif_slots": scale["first_motif_slots"]}
        protocol = parent | {"population": population,
                             "split": core["split"] | {"sites": scale["sites"]},
                             "execution": registered["execution"]}
        return visit(output / slot["id"], slot, protocol, core, executable if source else None)

    if source:
        with ThreadPoolExecutor(max_workers=registered["execution"]["workers"]) as workers:
            rows = list(workers.map(evaluate, slots))
    else:
        rows = list(map(evaluate, slots))
    summaries = {name: summarize([row for row in rows if row["scale"] == name], size, plan, mode) for name in scales}
    report = {"mode": mode, "design": plan, "evaluator_sha256": manifest["evaluator_sha256"], "groups": len(rows),
              "ledger_sha256": digest(compact(rows).encode()), "scales": summaries,
              "passed": all(summary["passed"] for summary in summaries.values())}
    if source:
        write_json(output / "ledger.json", rows)
        write_json(output / "report.json", report)
    elif (json.loads((output / "ledger.json").read_bytes()) != rows or
          json.loads((output / "report.json").read_bytes()) != report):
        raise ValueError("reconstructed results differ from archive")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=PROTOCOL)
    subcommands = parser.add_subparsers(dest="action", required=True)
    subcommands.add_parser("plan")
    for action in ("smoke", "run", "audit"):
        command = subcommands.add_parser(action)
        command.add_argument("output", type=Path)
        if action != "audit":
            command.add_argument("--evaluator", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "plan":
            result = design(args.protocol)[-1]
        else:
            mode = args.action
            if mode == "audit":
                mode = json.loads((args.output / "manifest.json").read_bytes())["mode"]
                if mode not in ("smoke", "run"):
                    raise ValueError("invalid archived mode")
            result = run(mode, args.output, getattr(args, "evaluator", None), protocol_path=args.protocol)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
