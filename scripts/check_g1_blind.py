"""Freeze, seal, run and reconstruct the G1 ordering panel."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess

from calibrate_g1_scales import CONDITIONS, ROOT, design, digest, visit
from calibrate_motifs import write_json
from check_extractor_history import compact
from repetition_growth import SCORERS, matched_traces


PROTOCOL = ROOT / "E01-G1-blind-ordering.json"
REPO = ROOT.parent
SOURCE_PATHS = ("CMakeLists.txt", "CMakePresets.json", "apps", "cmake", "include",
                "protocols", "scripts", "src", "tests")
REHEARSAL = b"G1 public rehearsal namespace v1"


def require(value, message):
    if not value:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_bytes())


def plan():
    config = read_json(PROTOCOL)
    registered, parent, core, scales, _ = design(ROOT / config["base_calibration"])
    repair = design(ROOT / config["small_scale_amendment"])[3]
    scales = scales | repair
    candidate = read_json(ROOT / registered["inputs"]["candidate"]["file"])["blind_criteria"]
    n = config["last_index"] - config["first_index"] + 1
    require([scale["sites"] for scale in scales.values()] == config["scales"]
            and tuple(config["conditions"]) == CONDITIONS
            and config["orderings"] == ["growth_ordering", "repetition_ordering"]
            and config["first_index"] == candidate["fixture_seed_indices"]["first"]
            and config["last_index"] == candidate["fixture_seed_indices"]["last"]
            and n == candidate["groups_per_scale"] and 2*n == candidate["registered_orderings_per_scale"]
            and config["minimum_orderings_per_scale"] == candidate["minimum_passing_orderings_per_scale"],
            "blind registration differs from the G1 candidate")
    protocols = {}
    for name, scale in scales.items():
        population = parent["population"] | {"slots": scale["slots"], "early_motif_slots": scale["first_motif_slots"]}
        protocols[name] = parent | {"population": population, "split": core["split"] | {"sites": scale["sites"]},
                                    "execution": config["execution"]}
    return config, core, protocols


def git(*args):
    return subprocess.check_output(["git", "-C", str(REPO), *args])


def source_digest():
    require(not git("status", "--porcelain", "--untracked-files=all", "--", *SOURCE_PATHS),
            "the scorer and protocol paths must be clean")
    paths = git("ls-files", "-z", "--", *SOURCE_PATHS).decode().rstrip("\0").split("\0")
    hashes = {name: digest((REPO / name).read_bytes()) for name in paths}
    return digest(compact(hashes).encode())


def freeze(output, binary, invariants):
    config, _, protocols = plan()
    source = source_digest()
    evaluator_hash = digest(binary.read_bytes())
    evidence = read_json(invariants)
    require(evidence["mode"] == "run" and evidence["passed"] and not evidence["failures"]
            and evidence["protocol_sha256"] == digest((ROOT / config["invariant_protocol"]).read_bytes())
            and evidence["tools_sha256"]["eval"] == evaluator_hash
            and evidence["passed_counts"] == config["required_invariant_checks"]
            and evidence["checked"] == sum(config["required_invariant_checks"].values())
            and [row["sites"] for row in evidence["scales"]] == [p["split"]["sites"] for p in protocols.values()],
            "the submitted evaluator lacks passing registered invariant evidence")
    record = {"registration": config["protocol"], "protocol_sha256": digest(PROTOCOL.read_bytes()),
              "submission_commit": git("rev-parse", "HEAD").decode().strip(), "source_sha256": source,
              "evaluator_sha256": evaluator_hash, "invariant_evidence_sha256": digest(invariants.read_bytes()),
              "invariant_checks": evidence["passed_counts"]}
    with output.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return record


def checked_freeze(path, config):
    record = read_json(path)
    require(record["registration"] == config["protocol"] and record["protocol_sha256"] == digest(PROTOCOL.read_bytes())
            and record["source_sha256"] == source_digest()
            and record["invariant_checks"] == config["required_invariant_checks"], "frozen source or invariant record differs")
    return record


def namespace_bytes(mode, path):
    if mode == "public_rehearsal":
        require(path is None, "public rehearsal uses its registered public namespace")
        return REHEARSAL
    require(path is not None, "the independent operator's private namespace file is required")
    data = path.read_bytes()
    require(len(data) == 32 and data != REHEARSAL, "the private namespace must be 32 random bytes")
    return data


def roster(config, protocols, mode, namespace):
    slots = []
    for name, protocol in protocols.items():
        for index in range(config["first_index"], config["last_index"] + 1):
            identity = f"{name}-{index}"
            domain = f"{config['protocol']}\n{mode}\n{identity}\n".encode()
            seed = digest(domain + namespace)
            traces = matched_traces(seed, identity, protocol)
            slots.append({"scale": name, "id": identity, "seed": seed,
                          "fixtures": {condition: digest(data) for condition, data in traces.items()}})
    return slots


def commitment(frozen, config, protocols, mode, namespace_file):
    namespace = namespace_bytes(mode, namespace_file)
    slots = roster(config, protocols, mode, namespace)
    public = {"mode": mode, "protocol_sha256": digest(PROTOCOL.read_bytes()),
              "freeze_sha256": digest(frozen.read_bytes()), "namespace_sha256": digest(namespace),
              "roster_sha256": digest(compact(slots).encode()), "groups": len(slots),
              "conditions": len(slots) * len(CONDITIONS), "scores": len(slots) * len(CONDITIONS) * len(SCORERS)}
    return public, slots


def seal(bundle, freeze_path, namespace_file, rehearsal):
    config, _, protocols = plan()
    checked_freeze(freeze_path, config)
    mode = "public_rehearsal" if rehearsal else "sealed"
    public, _ = commitment(freeze_path, config, protocols, mode, namespace_file)
    bundle.mkdir()
    shutil.copyfile(freeze_path, bundle / "freeze.json")
    write_json(bundle / "seal.json", public)
    return public


def evaluate(config, core, protocols, slots, attempt, evaluator=None):
    def visit_slot(slot):
        row = visit(attempt / slot["id"], slot, protocols[slot["scale"]], core, evaluator)
        require({name: item["trace_sha256"] for name, item in row["conditions"].items()} == slot["fixtures"],
                f"fixture differs from sealed bytes at {slot['id']}")
        return row

    if evaluator:
        with ThreadPoolExecutor(max_workers=config["execution"]["workers"]) as workers:
            return list(workers.map(visit_slot, slots))
    return list(map(visit_slot, slots))


def summarize(config, protocols, public, rows):
    reports = {}
    for name in protocols:
        selected = [row for row in rows if row["scale"] == name]
        passed = {ordering: sum(row[ordering] for row in selected) for ordering in config["orderings"]}
        n = 2 * len(selected)
        reports[name] = {"sites": protocols[name]["split"]["sites"], "registered_orderings": n,
                         "passing_orderings": passed, "conditions": dict(Counter(
                             item["status"] for row in selected for item in row["conditions"].values())),
                         "passed": sum(passed.values()) >= config["minimum_orderings_per_scale"]}
    return {"commitment": public, "scales": reports, "invariants": config["required_invariant_checks"],
            "ledger_sha256": digest(compact(rows).encode()), "passed": all(scale["passed"] for scale in reports.values())}


def attempt_panel(bundle, namespace_file, binary=None, recovery_ledger=None):
    config, core, protocols = plan()
    freeze_path = bundle / "freeze.json"
    frozen = checked_freeze(freeze_path, config)
    sealed = read_json(bundle / "seal.json")
    require(sealed["mode"] in ("sealed", "public_rehearsal"), "unknown seal mode")
    public, slots = commitment(freeze_path, config, protocols, sealed["mode"], namespace_file)
    require(public == sealed, "namespace, fixtures or frozen receipt differ from the published commitment")
    attempt = bundle / "attempt"
    evaluator = (attempt / "clab-eval").resolve()
    if binary:
        require(digest(binary.read_bytes()) == frozen["evaluator_sha256"], "evaluator differs from frozen submission")
        attempt.mkdir()
        shutil.copy2(binary, evaluator)
    require(attempt.is_dir() and digest(evaluator.read_bytes()) == frozen["evaluator_sha256"],
            "attempt lacks the frozen evaluator")
    rows = evaluate(config, core, protocols, slots, attempt, evaluator if binary else None)
    report = summarize(config, protocols, public, rows)
    report_path = attempt / "report.json"
    ledger_path = attempt / "ledger.json"
    if binary:
        write_json(ledger_path, rows)
        write_json(report_path, report)
    elif report_path.exists():
        require(read_json(report_path) == report and read_json(ledger_path) == rows,
                "reconstruction differs from the closed archive")
    # With an interrupted attempt, report every reserved missing condition after workers have stopped.
    if recovery_ledger:
        with recovery_ledger.open("x", encoding="utf-8") as stream:
            json.dump(rows, stream, indent=2, sort_keys=True)
            stream.write("\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    submit = actions.add_parser("freeze")
    submit.add_argument("output", type=Path)
    submit.add_argument("--eval", type=Path, required=True)
    submit.add_argument("--invariants", type=Path, required=True)
    for action in ("seal", "run", "audit"):
        command = actions.add_parser(action)
        command.add_argument("bundle", type=Path)
        command.add_argument("--namespace-file", type=Path)
        if action == "seal":
            command.add_argument("--freeze", type=Path, required=True)
            command.add_argument("--rehearsal", action="store_true")
        elif action == "run":
            command.add_argument("--eval", type=Path, required=True)
        else:
            command.add_argument("--recovery-ledger", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "freeze":
            report = freeze(args.output, args.eval, args.invariants)
        elif args.action == "seal":
            report = seal(args.bundle, args.freeze, args.namespace_file, args.rehearsal)
        else:
            report = attempt_panel(args.bundle, args.namespace_file, getattr(args, "eval", None),
                                   getattr(args, "recovery_ledger", None))
    except (KeyError, OSError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
