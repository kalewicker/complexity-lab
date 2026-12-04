"""Independently decode and verify a completed joint lifecycle run from raw receipts."""

import argparse
from collections import Counter
import csv
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from io import StringIO
from itertools import permutations
import json
from math import comb, fsum
from pathlib import Path
import struct


def binary(path):
    data = path.read_bytes()
    magic, major, minor, marker, length = struct.unpack_from("<4sHHII", data)
    assert (magic, major, minor, marker) == (b"CLTR", 1, 0, 0x01020304)
    header = json.loads(data[16:16 + length])
    assert header["exact"] and header["fixed_sites"] and header["encoding"] == "categorical-u32"
    frames = []
    at = 16 + length
    while at < len(data):
        kind, version, flags, seq, time, work, payload, decoded = struct.unpack_from("<HHIQdQII", data, at)
        at += 44
        assert version == 1 and flags == 0 and seq == len(frames)
        if not kind:
            assert at == len(data) and payload == decoded == 0
            return header, frames, sha256(data).hexdigest()
        assert kind == 1 and payload == decoded == 144 and time == work == seq
        frames.append(struct.unpack_from("<36I", data, at))
        at += payload
    raise AssertionError("missing end chunk")


@lru_cache(None)
def enumerate_tail(positions, width):
    hits = 0
    pattern = tuple(range(width))
    for arrangement in permutations(range(6)):
        row = dict(zip(positions, arrangement, strict=True))
        if any(tuple(row.get(site + j) for j in range(width)) == pattern for site in positions):
            hits += 1
    return Fraction(hits, 720)


def stamp_id(pattern):
    payload = json.dumps(["categorical.frozen_motif.v1", pattern], separators=(",", ":")).encode()
    return sha256(payload).hexdigest()


def hits(frames, definition):
    width = len(definition)
    return [f"{frame}:{site}" for frame, labels in enumerate(frames)
            for site in range(37 - width) if labels[site:site + width] == definition]


def bounds(options):
    return {name: {"types": sum(fn(possibility) for possibility in options.values()),
                   "definition_bits": sum((32 * len(pattern) + 2 * len(pattern).bit_length() - 1) * fn(possibility)
                                          for pattern, possibility in options.items())}
            for name, fn in (("lower", min), ("upper", max))}


def audit(archive):
    joint = json.loads(Path(__file__).resolve().parents[1].joinpath("protocols/E01-F10-F18-joint-confirmation.json").read_text())
    lifecycle = json.loads(Path(__file__).resolve().parents[1].joinpath("protocols/E01-F10-F18-joint-lifecycle.json").read_text())
    multi = json.loads(Path(__file__).resolve().parents[1].joinpath("protocols/E01-F10-F18-multi-motif-lifecycle.json").read_text())
    timelines = multi["probes"] | lifecycle["extra_timelines"]
    report = json.loads((archive / "report.json").read_text())
    ledger = json.loads((archive / "ledger.json").read_text())
    patterns = {name: tuple(labels) for name, labels in joint["families"].items()}
    checked = Counter()
    outcomes = Counter()
    manifest = json.loads((archive / "manifest.json").read_text())
    assert manifest["mode"] == report["mode"] == "run"
    assert len(ledger) == len(manifest["slots"]) == report["histories"] == 1200
    assert [(row["id"], row["stratum"]) for row in ledger] == [
        (slot["id"], slot["stratum"]) for slot in manifest["slots"]
    ]
    assert len({row["id"] for row in ledger}) == len(ledger)
    serialized = json.dumps(ledger, sort_keys=True, separators=(",", ":")).encode()
    assert sha256(serialized).hexdigest() == report["ledger_sha256"]


    enumerate_tail.cache_clear()

    for row in ledger:
        if row["status"] in ("unresolved", "unstarted"):
            outcomes[row["stratum"], row["status"]] += 1
            continue
        name = row["stratum"]
        spec = lifecycle["population"]["strata"][name]
        timeline = timelines[spec["timeline"]]
        group = archive / row["id"]
        seen, supports, confirmed = {}, {}, {}
        for checkpoint in joint["scored_checkpoints"]:
            path = group / "prefix" / f"{checkpoint:02}.cltr"
            meta, frames, hash_value = binary(path)
            receipt = json.loads(path.with_suffix(".json").read_text())
            assert meta["run_id"].endswith(f"-{checkpoint:03}")
            assert receipt["trace_sha256"] == hash_value and receipt["returncode"] == 0
            seen[tuple(frames[5:])] = checkpoint, path
            score, = csv.DictReader(StringIO(receipt["stdout"]))
            assert score["status"] == "valid"
            first_charge = int(score["baseline_model_bits"]) + int(score["baseline_test_bits"]) - (
                int(score["first_model_bits"]) + int(score["first_test_bits"]))
            second_charge = int(score["charged_gain_vs_first_bits"]) if score["charged_gain_vs_first_bits"] else 0
            definitions = [tuple(map(int, score[f"{entry}_pattern"].split())) for entry in ("first", "second")]
            role_names = [next((role for role, family in patterns.items() if definition and set(definition) <= set(family)), None)
                          for definition in definitions]
            checked["prefix_folds"] += 1
            if set(role_names) != patterns.keys():
                continue
            for entry, role, definition, gain in zip(("first", "second"), role_names, definitions,
                                                     (first_charge, second_charge), strict=True):
                where = hits(frames[5:], definition)
                assert where == score[f"{entry}_test_placements"].split()
                family = patterns[role]
                sites = tuple(i for i, item in enumerate(frames[5]) if item in family)
                normalized = tuple(site - sites[0] for site in sites)
                tail = enumerate_tail(normalized, len(definition)) if where else Fraction(1)
                checked["prefix_tails"] += 1
                if where and gain > 0 and tail <= Fraction(1, 30):
                    unique = supports.setdefault(definition, {})
                    unique.setdefault(tuple(frames[5:]), checkpoint)
                    if len(unique) >= 3 and checkpoint - min(unique.values()) >= 2:
                        confirmed.setdefault(definition, checkpoint)
        assert {stamp_id(pattern): date for pattern, date in confirmed.items()} == row["confirmed_at"]
        pending = {role: len(supports[pattern]) for role, pattern in patterns.items()
                   if pattern in supports and pattern not in confirmed}
        assert pending == row["pending_supports"]
        if name == "late_candidate" and pending.get("B") == 2:
            checked["two_support_candidates"] += 1
        states = dict.fromkeys(confirmed, "active")
        misses = dict.fromkeys(confirmed, 0)
        earlier = {}
        for probe, registered in zip(row["probes"], timeline, strict=True):
            checkpoint = probe["checkpoint"]
            source = registered["input"]
            path = group / f"{checkpoint:02}.cltr"
            sample = None
            whole = None
            copied = None
            if path.exists():
                _, frames, hash_value = binary(path)
                receipt = json.loads(path.with_suffix(".json").read_text())
                assert receipt["trace_sha256"] == hash_value and receipt["status"] == "exited" and receipt["code"] == 0
                actual = list(csv.DictReader(StringIO(receipt["stdout"])))
                assert [(int(record["sequence"]), tuple(map(int, record["labels"].split()))) for record in actual] == list(enumerate(frames))
                checked["probe_inspections"] += 1
                sample = tuple(frames[5:])
                if len(sample) == 2:
                    assert source == "short"
                    whole = "short"
                elif sample in seen:
                    copied, original = seen[sample]
                    assert source == f"copy:{copied}"
                    assert frames[:5] != binary(original)[1][:5]
                    whole = "stale_copy"
                    checked["prefix_copies" if copied < 7 else "probe_copies"] += 1
                else:
                    seen[sample] = checkpoint, path
                    for pattern, tag in zip(patterns.values(), source, strict=True):
                        assert len(hits(sample, pattern)) == {"present": 3, "mixed": 1, "absent": 0}[tag]
                    if name.startswith("late_") and patterns["B"] not in confirmed and source[1] == "present":
                        checked["fresh_unadmitted_B_presence"] += 1
            else:
                assert source == "gap"
                whole = "gap"
            evidence, actual_states, possibilities, events = {}, {}, {}, []
            for pattern in confirmed:
                coverage = whole
                if coverage is None:
                    count = len(hits(sample, pattern))
                    coverage = "absent" if not count else "present" if count == 3 else "mixed"
                evidence[pattern] = coverage
                if coverage == "present":
                    if states[pattern] != "active":
                        events.append((pattern, "reused"))
                    states[pattern], misses[pattern] = "active", 0
                    possibilities[pattern] = (1,)
                    actual_states[pattern] = "active"
                elif coverage == "absent":
                    if states[pattern] == "active":
                        events.append((pattern, "lost"))
                    if states[pattern] != "retired":
                        misses[pattern] += 1
                        states[pattern] = "dormant" if misses[pattern] == 1 else "retired"
                        if states[pattern] == "retired":
                            events.append((pattern, "retired"))
                    possibilities[pattern] = (0,)
                    actual_states[pattern] = states[pattern]
                else:
                    possibilities[pattern] = (0, 1)
                    actual_states[pattern] = "unknown_coverage"
            assert probe["states"] == [actual_states.get(pattern, "unknown_coverage" if pattern in supports else None)
                                      for pattern in patterns.values()]
            assert probe["evidence"] == [evidence.get(pattern) for pattern in patterns.values()]
            role_names = {pattern: role for role, pattern in patterns.items()}
            reported = sorted(f"{role_names.get(pattern, stamp_id(pattern))}:{event}" for pattern, event in events)
            assert reported == probe["events"]
            if copied is not None:
                assert not events
            checked.update(reported)
            assert bounds(possibilities) == probe["active"]
            if checkpoint >= 9:
                old = earlier[checkpoint - 2]
                intersection = {pattern: tuple(x * y for x in options for y in old[pattern])
                                for pattern, options in possibilities.items()}
                retained = bounds(intersection)
                assert retained == probe["retained"]
                checked["exact_retention" if retained["lower"] == retained["upper"] else "bounded_retention"] += 1
            earlier[checkpoint] = possibilities
            checked["probe_checkpoints"] += 1
        target = {patterns[role] for role in spec["admit"]}
        if confirmed.keys() - target:
            verdict = "unexpected_admission"
        elif confirmed.keys() != target:
            verdict = "missed_admission"
        elif any(pending.get(role) != count for role, count in spec.get("pending", {}).items()):
            verdict = "incorrect_prefix"
        else:
            verdict = "correct" if all(not probe["differences"] for probe in row["probes"]) else "incorrect_lifecycle"
        assert verdict == row["status"]
        outcomes[name, verdict] += 1
        checked["histories"] += 1

    for name, stratum in report["strata"].items():
        assert stratum["histories"] == sum(count for (other, _), count in outcomes.items() if other == name) == 240
        assert stratum["passed"] == (outcomes[name, "correct"] >= report["design"]["minimum_correct_histories"])
        assert stratum["statuses"] == {kind: count for (other, kind), count in outcomes.items() if other == name}
        misses = 240 - outcomes[name, "correct"]
        upper = 10**6 - stratum["correct_rate_lower_millionths"]

        def cdf(p):
            return fsum(comb(240, i) * p**i * (1 - p)**(240 - i) for i in range(misses + 1))

        assert cdf(upper / 10**6) <= 1 / 100 < cdf((upper - 1) / 10**6)
        checked["confidence_bounds"] += 1
    assert report["passed"] == all(stratum["passed"] for stratum in report["strata"].values())
    checked["enumerated_orders"] = enumerate_tail.cache_info().currsize * 720
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="directory produced by the registered run")
    args = parser.parse_args()
    if not __debug__:
        parser.exit(1, "Run the independent audit with Python assertions enabled.\n")
    print(json.dumps(audit(args.archive), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
