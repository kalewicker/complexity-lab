"""Replay exact categorical motif history from supported window artifacts."""

import argparse
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path


INPUT_SCHEMA = "categorical.motif_history_windows.v1"
OUTPUT_SCHEMA = "categorical.motif_history.v1"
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


def read_observations(record):
    coverage = record["coverage"]
    items = record["motifs"]
    if (coverage not in ("complete", "unknown") or not isinstance(items, list)
            or (coverage == "unknown" and items)):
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


def replay(header, windows):
    if (header["schema"] != INPUT_SCHEMA or not isinstance(header["scope"], str) or not header["scope"]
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
        observed = read_observations(record)
        covered = record["coverage"] == "complete"
        events = []
        if covered:
            for pattern, (support, _) in sorted(observed.items()):
                if pattern not in catalog:
                    motif = catalog[pattern] = Motif(pattern, checkpoint, checkpoint)
                    events.append({"kind": "candidate", "id": motif.id})
                motif = catalog[pattern]
                transition = motif.observe(checkpoint, support, policy)
                if transition:
                    events.append({"kind": transition, "id": motif.id})
            for pattern in sorted(catalog.keys() - observed.keys()):
                motif = catalog[pattern]
                events.extend({"kind": kind, "id": motif.id} for kind in motif.miss(policy))
        active = {key for key, motif in catalog.items() if motif.state == "active"} if covered else None
        archived = {key for key, motif in catalog.items() if motif.confirmed_at is not None}
        anchor = checkpoint - policy.retention_lag
        old = snapshots.get(anchor)
        retained = None if active is None or old is None else active & old
        snapshots = {stamp: values for stamp, values in snapshots.items() if stamp > anchor}
        snapshots[checkpoint] = active
        history.append({
            "checkpoint": checkpoint, "coverage": record["coverage"],
            "active": totals(catalog, active) if active is not None else None,
            "archived": totals(catalog, archived),
            "retained_at_lag": totals(catalog, retained) if retained is not None else None,
            "events": sorted(events, key=lambda event: (event["id"], event["kind"])),
            "motifs": [catalog[key].describe(covered, observed[key][1] if key in observed else 0)
                       for key in sorted(catalog)],
        })
    return {"schema": OUTPUT_SCHEMA, "scope": header["scope"], "model": MODEL,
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
