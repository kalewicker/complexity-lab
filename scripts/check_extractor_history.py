"""Exercise the held-out motif extractor and exact history on a fixed fixture roster."""

import argparse
from collections import Counter
import csv
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path

from calibrate_motifs import (SITE_PROTOCOL, checked_rank, encode_world, load_protocol,
                              score_receipt, seeded_slot, world_frames, write_json)
from motif_history import INPUT_SCHEMA, MODEL, categorical_definition, read_history


PROTOCOL = load_protocol("E01-F10-F18-extractor-history.json", "--categorical-motif-site-evidence", True)
EXTRACTOR = replace(SITE_PROTOCOL, command=PROTOCOL.command)


def digest(data):
    return sha256(data).hexdigest()


def compact(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def fixture(mode, group, checkpoint, kind):
    slot = seeded_slot(PROTOCOL.data["protocol"], mode, group, checkpoint)
    if kind == "missing":
        return slot, None
    input_slot = seeded_slot(PROTOCOL.data["protocol"], mode, group, 0) if kind == "alias" else slot
    frames = list(world_frames(input_slot | {"stratum": EXTRACTOR.strata[1]}, EXTRACTOR))
    train, guard, test, sites = EXTRACTOR.split
    # Each ordinary window gets a disjoint set of nuisance labels.
    label_offset = (0 if kind == "alias" else checkpoint) * 1000
    frames = [[label + label_offset if label >= 100 else label for label in frame] for frame in frames]

    def empty_frame(i):
        return list(range(20000 + i * sites, 20000 + (i + 1) * sites))

    if kind == "alias":
        frames[train] = empty_frame(train)
    elif kind == "empty":
        frames = [empty_frame(i) for i in range(len(frames))]
    elif kind == "weak":
        for i in range(train + guard + 1, train + guard + test):
            frames[i] = empty_frame(i)
    elif kind == "short":
        frames.pop()
    return slot, frames


def placements(frames, pattern, *, nonoverlapping=False):
    found = []
    for i, frame in enumerate(frames):
        start = 0
        while start <= len(frame) - len(pattern):
            if frame[start:start + len(pattern)] == pattern:
                found.append(f"{i}:{start}")
                start += len(pattern) if nonoverlapping else 1
            else:
                start += 1
    return found


def checked_window(checkpoint, scope, slot, frames, receipt, known_patterns, *, rank_cutoff=None):
    window = {"checkpoint": checkpoint, "coverage": "unknown", "motifs": []}
    if frames is None:
        return window, {"evidence": "missing"}
    if receipt["status"] != "exited" or receipt["returncode"] != 0:
        return window, {"evidence": "extractor_failure"}

    train, guard, test, _ = EXTRACTOR.split
    start = train + guard
    row, = csv.DictReader(io.StringIO(receipt["stdout"]))
    if row["run_id"] != slot["id"] or row["code_id"] != MODEL:
        raise ValueError("receipt has the wrong trace or code identity")
    if row["status"] != "valid":
        incomplete = (len(frames) == start + test - 1 and row["status"] == "insufficient_data"
                      and row["reason"] == "too_few_snapshots"
                      and row["test_seen"] == str(test - 1) and not row["p_numerator"]
                      and not row["motif_pattern"] and not row["test_placements"])
        return window, {"evidence": "incomplete_split" if incomplete else "extractor_failure"}

    rank = checked_rank(receipt["stdout"], slot, EXTRACTOR)
    boundary_fields = ("train_end_sequence", "test_start_sequence", "test_end_sequence")
    if (len(frames) != start + test or tuple(int(row[key]) for key in boundary_fields)
            != (train - 1, start, start + test - 1)):
        raise ValueError("receipt scores a different fixture fold")

    heldout = frames[start:]
    pattern = [int(label) for label in row["motif_pattern"].split()]
    starts = row["test_placements"].split()
    supported = False
    if row["charged_gain_bits"]:
        if rank_cutoff is None:
            rank_cutoff = Fraction(*EXTRACTOR.data["decision"]["rank_cutoff"])
        motif_id, model_bits = categorical_definition(pattern)
        if starts != placements(heldout, pattern, nonoverlapping=True):
            raise ValueError("extractor placements disagree with an independent held-out scan")
        if int(row["model_bits"]) != model_bits or int(row["occurrences"]) != len(starts):
            raise ValueError("extractor definition charge or occurrence count differs")
        supported = bool(starts and int(row["charged_gain_bits"]) > 0 and Fraction(*rank) <= rank_cutoff)
    elif pattern or starts:
        raise ValueError("receipt supplies a pattern without an admitted training model")

    details = {"rank": list(rank), "charged_gain_bits": int(row["charged_gain_bits"] or "0")}
    checked = known_patterns | ({tuple(pattern)} if pattern else set())
    for other in checked:
        if supported and other == tuple(pattern):
            continue
        if placements(heldout, list(other)):
            return window, details | {"evidence": "present_without_support"}

    window["coverage"] = "complete"
    if not supported:
        return window, details | {"evidence": "checked_absence"}

    # Alias changes to run metadata, guard labels and the null seed add no evidence.
    support_id = digest(compact(["categorical.fixed_site_fold.v1", scope, frames[:train], heldout]).encode())
    window["motifs"].append({"pattern": pattern, "support_id": support_id, "occurrence_ids": starts})
    return window, details | {"evidence": "supported", "motif_id": motif_id, "support_id": support_id,
                             "placements": starts}


def visit_group(directory, mode, group, evaluator=None):
    timeline = PROTOCOL.data["timeline"]
    header = {"schema": INPUT_SCHEMA, "scope": group, "model": MODEL, "policy": PROTOCOL.data["policy"]}
    windows, ledger, known_patterns = [], [], set()
    for checkpoint, target in enumerate(timeline):
        slot, frames = fixture(mode, group, checkpoint, target["input"])
        trace = directory / f"{checkpoint:02}.cltr"
        receipt_path = directory / f"{checkpoint:02}.json"
        if frames is None:
            if trace.exists() or receipt_path.exists():
                raise ValueError("an observation was supplied for a registered missing window")
            receipt = None
        else:
            expected_trace = encode_world(slot, frames)
            if evaluator is not None:
                trace.write_bytes(expected_trace)
                receipt = score_receipt(evaluator, trace, slot, EXTRACTOR)
                write_json(receipt_path, receipt | {"trace_sha256": digest(expected_trace)})
            actual_trace = trace.read_bytes()
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            if actual_trace != expected_trace or receipt["trace_sha256"] != digest(actual_trace):
                raise ValueError("fixture trace or receipt digest changed")
        window, details = checked_window(checkpoint, group, slot, frames, receipt, known_patterns)
        known_patterns.update(tuple(item["pattern"]) for item in window["motifs"])
        windows.append(window)
        ledger.append(details)

    stream = "".join(compact(record) + "\n" for record in (header, *windows))
    stream_path = directory / "windows.jsonl"
    if evaluator is not None:
        stream_path.write_text(stream, encoding="utf-8")
    if stream_path.read_text(encoding="utf-8") != stream:
        raise ValueError("archived history input differs from the checked receipts")
    history = read_history(stream_path)
    motif_id, bits = categorical_definition(PROTOCOL.data["pattern"])
    for checkpoint, (target, actual, details) in enumerate(zip(timeline, history["windows"], ledger, strict=True)):
        motif = actual["motifs"][0] if len(actual["motifs"]) == 1 else {}
        retained = actual["retained_at_lag"]
        active = None if target["state"] == "unknown_coverage" else int(target["state"] == "active")
        occurrences = {"supported": EXTRACTOR.split[2], "checked_absence": 0}.get(target["evidence"])
        checks = {
            "evidence": details["evidence"] == target["evidence"],
            "motif": motif.get("id") == motif_id and motif.get("definition_bits") == bits,
            "state": motif.get("state") == target["state"],
            "events": actual["events"] == [{"kind": kind, "id": motif_id} for kind in target["events"]],
            "supports": motif.get("support_windows") == target["supports"],
            "absences": motif.get("complete_absences") == target["absences"],
            "occurrences": motif.get("occurrences") == occurrences,
            "confirmation": motif.get("confirmed_at") == (4 if checkpoint >= 4 else None),
            "active": actual["active"] == totals(active, bits),
            "archive": actual["archived"] == totals(int(checkpoint >= 4), bits),
            "retention": retained == totals(target["retained"], bits),
        }
        details.update(checkpoint=checkpoint, observed=actual, failed=[key for key, passed in checks.items() if not passed])
    return ledger


def totals(count, bits):
    return None if count is None else {"types": count, "definition_bits": count * bits}


def panel(output, mode, evaluator=None):
    groups = PROTOCOL.data["population"][f"{mode}_groups"]
    timeline = PROTOCOL.data["timeline"]
    if (EXTRACTOR.data["protocol"] != PROTOCOL.data["site_calibration"]
            or EXTRACTOR.digest != PROTOCOL.data["site_calibration_sha256"]):
        raise ValueError("history protocol pins a different calibration")
    if evaluator is not None:
        output.mkdir()
        write_json(output / "manifest.json", {"mode": mode, "protocol_sha256": PROTOCOL.digest,
                                             "extractor_sha256": digest(evaluator.read_bytes())})
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    if manifest["mode"] != mode or manifest["protocol_sha256"] != PROTOCOL.digest:
        raise ValueError("archive manifest does not match the selected protocol and roster")
    ledger = []
    for index in range(groups):
        group = f"group-{index:03}"
        directory = output / group
        try:
            if evaluator is not None:
                directory.mkdir()
            rows = visit_group(directory, mode, group, evaluator)
            ledger.append({"group": group, "windows": rows})
        except (KeyError, OSError, TypeError, ValueError) as error:
            ledger.append({"group": group, "error": str(error), "windows": []})
    if evaluator is not None:
        write_json(output / "ledger.json", ledger)
    elif json.loads((output / "ledger.json").read_text(encoding="utf-8")) != ledger:
        raise ValueError("read-only replay differs from the archived ledger")
    matched = sum(not window["failed"] for group in ledger for window in group["windows"])
    summary = {
        "protocol": PROTOCOL.data["protocol"], "manifest": manifest, "groups": groups,
        "groups_passed": sum(len(group["windows"]) == len(timeline)
                             and all(not window["failed"] for window in group["windows"]) for group in ledger),
        "planned_windows": groups * len(timeline), "matched_windows": matched,
        "evidence": Counter(window["evidence"] for group in ledger for window in group["windows"]),
        "events": Counter(event["kind"] for group in ledger for window in group["windows"]
                          for event in window["observed"]["events"]),
        "ledger_sha256": digest(compact(ledger).encode()),
        "passed": matched == groups * len(timeline),
    }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("smoke", "development", "audit"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--evaluator", type=Path)
    args = parser.parse_args()
    try:
        if (args.action == "audit") != (args.evaluator is None):
            raise ValueError("an evaluator is required for execution only")
        mode = (json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))["mode"]
                if args.action == "audit" else args.action)
        result = panel(args.output, mode, args.evaluator.resolve(strict=True) if args.evaluator else None)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
