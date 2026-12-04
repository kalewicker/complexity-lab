"""Replay exact categorical motif history from supported window artifacts."""

import argparse
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path


INPUT_SCHEMA = "categorical.motif_history_windows.v1"
OUTPUT_SCHEMA = "categorical.motif_history.v1"
COVERAGE_INPUT_SCHEMA = "categorical.motif_history_windows.v2"
COVERAGE_OUTPUT_SCHEMA = "categorical.motif_history.v2"
MODEL = "categorical.frozen_motif.v1"


def integer(value, minimum):
    return type(value) is int and value >= minimum


def validate_pattern(pattern):
    if (not isinstance(pattern, (tuple, list)) or not 2 <= len(pattern) <= 6
            or any(not integer(label, 0) or label >= 2**32 for label in pattern)):
        raise ValueError("expected a categorical motif of two through six u32 labels")


def categorical_definition(pattern):
    validate_pattern(pattern)
    payload = json.dumps([MODEL, pattern], separators=(",", ":")).encode()
    width = len(pattern)
    return sha256(payload).hexdigest(), 32 * width + 2 * width.bit_length() - 1


@dataclass(frozen=True)
class Policy:
    minimum_support_windows: int
    minimum_checkpoint_span: int
    retire_after_complete_absences: int
    retention_lag: int

    @classmethod
    def read(cls, table):
        policy = cls(**table)
        if not (integer(policy.minimum_support_windows, 1)
                and integer(policy.minimum_checkpoint_span, 0)
                and integer(policy.retire_after_complete_absences, 1)
                and integer(policy.retention_lag, 1)):
            raise ValueError("invalid history policy")
        return policy


@dataclass
class Motif:
    pattern: tuple
    first_seen: int
    last_seen: int
    id: str = field(init=False)
    definition_bits: int = field(init=False)
    supports: set = field(default_factory=set)
    confirmed_at: int | None = None
    state: str = "candidate"
    complete_absences: int = 0

    def __post_init__(self):
        self.id, self.definition_bits = categorical_definition(self.pattern)

    def observe(self, checkpoint, support, policy):
        self.last_seen = checkpoint
        self.complete_absences = 0
        novel_support = support not in self.supports
        self.supports.add(support)
        if self.confirmed_at is None:
            if (novel_support and len(self.supports) >= policy.minimum_support_windows
                    and checkpoint - self.first_seen >= policy.minimum_checkpoint_span):
                self.confirmed_at = checkpoint
                self.state = "active"
                return "confirmed"
        elif self.state != "active":
            self.state = "active"
            return "reused"
        return None

    def miss(self, policy):
        if self.state in ("candidate", "retired"):
            return ()
        events = ["lost"] if self.state == "active" else []
        self.complete_absences += 1
        self.state = "dormant"
        if self.complete_absences >= policy.retire_after_complete_absences:
            self.state = "retired"
            events.append("retired")
        return events

    def describe(self, coverage, observation):
        return {"id": self.id, "pattern": list(self.pattern), "definition_bits": self.definition_bits,
                "first_seen": self.first_seen, "last_seen": self.last_seen, "confirmed_at": self.confirmed_at,
                "state": self.state if coverage else "unknown_coverage",
                "support_windows": len(self.supports), "complete_absences": self.complete_absences,
                "occurrences": observation if coverage else None}


def read_observations(record, per_motif=False):
    items = record["motifs"]
    if not isinstance(items, list):
        raise ValueError("expected a list of motif observations")
    if not per_motif and (record["coverage"] not in ("complete", "unknown")
                          or (record["coverage"] == "unknown" and items)):
        raise ValueError("expected complete coverage or an empty unknown window")
    observed = {}
    for item in items:
        pattern = item["pattern"]
        if not isinstance(pattern, list):
            raise ValueError("expected a categorical motif label list")
        validate_pattern(pattern)
        support = item["support_id"]
        occurrences = item["occurrence_ids"]
        if not isinstance(support, str) or not support:
            raise ValueError("expected a nonempty support identifier")
        if (not isinstance(occurrences, list) or not occurrences
                or any(not isinstance(name, str) or not name for name in occurrences)
                or len(set(occurrences)) != len(occurrences)):
            raise ValueError("expected distinct nonempty occurrence identifiers")
        key = tuple(pattern)
        if key in observed:
            raise ValueError("duplicate motif definition in one window")
        observed[key] = (support, len(occurrences))
    return observed


def totals(catalog, keys):
    return {"types": len(keys), "definition_bits": sum(catalog[key].definition_bits for key in keys)}


def checked_absences(record, catalog, observed):
    if "coverage" in record or not isinstance(record["checked_absent"], list):
        raise ValueError("v2 requires explicit checked absences")
    absent = set()
    for pattern in record["checked_absent"]:
        if not isinstance(pattern, list):
            raise ValueError("expected a categorical motif label list")
        validate_pattern(pattern)
        key = tuple(pattern)
        if key in absent or key in observed or key not in catalog:
            raise ValueError("checked absence must be unique, already tracked, and separate from presence")
        absent.add(key)
    return absent


def bounded_totals(catalog, lower, upper):
    bounds = {"lower": totals(catalog, lower), "upper": totals(catalog, upper)}
    return (bounds["lower"] if lower == upper else None), bounds


def replay(header, windows):
    per_motif = header["schema"] == COVERAGE_INPUT_SCHEMA
    if (header["schema"] not in (INPUT_SCHEMA, COVERAGE_INPUT_SCHEMA) or
            not isinstance(header["scope"], str) or not header["scope"]
            or header["model"] != MODEL):
        raise ValueError("expected a versioned categorical motif history stream for one scope")
    policy = Policy.read(header["policy"])
    catalog, snapshots = {}, {}
    history = []
    previous = -1
    for record in windows:
        checkpoint = record["checkpoint"]
        if not integer(checkpoint, 0) or checkpoint <= previous:
            raise ValueError("checkpoints must be strictly increasing nonnegative integers")
        previous = checkpoint
        observed = read_observations(record, per_motif)
        if per_motif:
            absent = checked_absences(record, catalog, observed)
            observed = {key: item for key, item in observed.items()
                        if key not in catalog or item[0] not in catalog[key].supports}
        else:
            absent = catalog.keys() - observed.keys() if record["coverage"] == "complete" else set()
        covered = set(observed) | absent
        events = []
        for pattern, (support, _) in sorted(observed.items()):
            if pattern not in catalog:
                motif = catalog[pattern] = Motif(pattern, checkpoint, checkpoint)
                events.append({"kind": "candidate", "id": motif.id})
            motif = catalog[pattern]
            transition = motif.observe(checkpoint, support, policy)
            if transition:
                events.append({"kind": transition, "id": motif.id})
        for pattern in sorted(absent):
            motif = catalog[pattern]
            events.extend({"kind": kind, "id": motif.id} for kind in motif.miss(policy))
        archived = {key for key, motif in catalog.items() if motif.confirmed_at is not None}
        anchor = checkpoint - policy.retention_lag
        old = snapshots.get(anchor)
        snapshots = {stamp: values for stamp, values in snapshots.items() if stamp > anchor}
        if per_motif:
            lower = {key for key in covered if catalog[key].state == "active"}
            upper = lower | (archived - covered)
            snapshots[checkpoint] = (lower, upper)
            active, active_bounds = bounded_totals(catalog, lower, upper)
            retained, retained_bounds = ((None, None) if old is None else
                                          bounded_totals(catalog, lower & old[0], upper & old[1]))
            coverage = "unknown" if not covered else "complete" if covered == catalog.keys() else "partial"
            accounting = {"active_bounds": active_bounds, "retained_bounds": retained_bounds}
        else:
            coverage = record["coverage"]
            active_keys = {key for key in covered if catalog[key].state == "active"} if coverage == "complete" else None
            retained_keys = None if active_keys is None or old is None else active_keys & old
            snapshots[checkpoint] = active_keys
            active = None if active_keys is None else totals(catalog, active_keys)
            retained = None if retained_keys is None else totals(catalog, retained_keys)
            accounting = {}
        history.append({
            "checkpoint": checkpoint, "coverage": coverage, "active": active,
            "archived": totals(catalog, archived),
            "retained_at_lag": retained,
            "events": sorted(events, key=lambda event: (event["id"], event["kind"])),
            "motifs": [catalog[key].describe(key in covered, observed[key][1] if key in observed else 0)
                       for key in sorted(catalog)],
            **accounting,
        })
    return {"schema": COVERAGE_OUTPUT_SCHEMA if per_motif else OUTPUT_SCHEMA, "scope": header["scope"], "model": MODEL,
            "policy": header["policy"], "windows": history}


def read_history(path):
    with path.open(encoding="utf-8") as stream:
        records = (json.loads(line) for line in stream)
        header = next(records, None)
        if header is None:
            raise ValueError("history stream has no header")
        return replay(header, records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stream", type=Path)
    args = parser.parse_args()
    try:
        result = read_history(args.stream)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
