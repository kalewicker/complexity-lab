"""Verify and replay the registered categorical candidate invariants."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from fractions import Fraction
import io
import json
from pathlib import Path
import shutil
import struct

from audit_repetition_support import read_frames
from calibrate_g1_scales import CONDITIONS, ROOT, assess, design, digest, score
from calibrate_motifs import FrameRandom, evaluator_receipt, write_json
from cltr_fixture import META, chunk, header
from repetition_growth import SCORERS, fixture_layout, matched_traces


PROTOCOL = ROOT / "E01-G1-categorical-invariants.json"
RENAME = {
    "reverse-u32": lambda x: 0xffffffff - x,
    "toggle-high-bit": lambda x: x ^ 0x80000000,
    "odd-affine": lambda x: ((x - 1) * 0x9e3779b1) & 0xffffffff,
}
EVIDENCE = {
    "single-evidence": ("--categorical-motif-site-evidence", (1, 42), ("motif_pattern",)),
    "pair-evidence": ("--categorical-motif-dictionary-temporal-evidence", (), ("first_pattern", "second_pattern")),
}
FAILURES = {
    "missing-end": "trace ended before a complete end chunk",
    "bad-post-window-checksum": "chunk checksum mismatch",
}
UNAVAILABLE = {
    "short-window": ("insufficient_data", "too_few_snapshots"),
    "short-sites": ("insufficient_data", "too_few_sites"),
    "variable-sites": ("unsupported", "fixed_sites_required"),
}


def require(value, message):
    if not value:
        raise ValueError(message)


def trace_bytes(run_id, rows, *, framing=None, metadata=None, kind=1):
    chunks, ordinals = [], {}
    meta = META | {"run_id": run_id} | (metadata or {})
    for i, row in enumerate(rows):
        if framing and i in (0, 3, 6):
            if framing == "grouped":
                chunks.append(chunk(77, len(chunks), i, i, b"annotation", flags=1))
            else:
                chunks.append(chunk(77, len(chunks), i, i, b"anno", flags=1))
                chunks.append(chunk(1, len(chunks), i, i, b"tation", flags=1, version=2))
        ordinals[str(len(chunks))] = str(i)
        payload = struct.pack(f"<{len(row)}I", *row) if kind == 1 else row
        chunks.append(chunk(kind, len(chunks), i, i, payload))
    chunks.append(chunk(0, len(chunks), len(rows) - 1, len(rows) - 1))
    return header(meta) + b"".join(chunks), ordinals


def lattice_payload(frame, rows, first, step):
    width = len(frame) // rows
    entity = [first + step*i for i in range(len(frame))]
    # Descending entity order, reversed endpoints, and vertical edges before horizontal edges.
    edges = [(entity[i], entity[j]) for i in reversed(range(len(frame)))
             for j in (i - width, i - 1) if j >= 0 and (j == i - width or i % width)]
    return (struct.pack("<3I", len(entity), len(edges), 2*len(edges))
            + b"".join(struct.pack("<QI", entity[i], frame[i]) for i in reversed(range(len(frame))))
            + b"".join(struct.pack("<Q4I", i + 1, 0, 2*i, 2, 0) for i in range(len(edges)))
            + b"".join(struct.pack("<QI", endpoint, 0) for edge in edges for endpoint in edge))


def semantic_wire(data):
    offset = 16 + struct.unpack_from("<I", data, 12)[0]
    return data[:12], json.loads(data[16:offset]), data[offset:]


class Receipts:
    def __init__(self, directory, tools, launch):
        self.directory = directory
        self.tools = tools
        self.launch = launch

    def path(self, relative, content):
        path = self.directory / relative
        if self.launch:
            path.write_bytes(content)
        require(path.read_bytes() == content, f"fixture digest differs for {relative}")
        return path

    def call(self, receipt, tool, *args):
        path = self.directory / (receipt + ".json")
        if self.launch:
            result = evaluator_receipt([str(self.tools[tool]), *map(str, args)], 20)
            write_json(path, result)
        return json.loads(path.read_bytes())


def csv_row(result):
    require(result["status"] == "exited" and result["returncode"] == 0, "CLI score did not resolve")
    row, = csv.DictReader(io.StringIO(result["stdout"]))
    require(None not in row and None not in row.values(), "malformed scorer response")
    return row


def evaluation(files, label, trace, frames, split, a, probe, condition, cutoff, ordinals, inverse=None):
    rows = {key: csv_row(files.call(f"{label}.{key}", "eval", flag, *split, trace))
            for key, flag in SCORERS.items()}
    for key, (flag, options, pattern_fields) in EVIDENCE.items():
        row = csv_row(files.call(f"{label}.{key}", "eval", flag, *split, *options, trace))
        regular = rows[key.split("-")[0]]
        require(all(row[field] == value for field, value in regular.items()), "evidence scorer costs differ")
        for field in pattern_fields:
            if inverse:
                row[field] = " ".join(str(inverse[int(symbol)]) for symbol in row[field].split())
        rows[key] = row
    decision = assess({key: rows[key] for key in SCORERS}, frames, condition, a, probe, split, cutoff)
    if inverse and decision["second_nominee"]:
        decision["second_nominee"] = [inverse[x] for x in decision["second_nominee"]]
    for row in rows.values():
        require(row["status"] == "valid" and row["exact"] == "true", "candidate test window is unavailable")
        for field in ("train_end_sequence", "test_start_sequence", "test_end_sequence"):
            row[field] = ordinals[row[field]]
    return {"rows": rows, "support": decision}


def availability(files, case, run_id, original, split, flat, core):
    if case == "missing-end":
        data = original[:-44]
    elif case == "bad-post-window-checksum":
        suffix = chunk(1, len(flat), len(flat), len(flat), struct.pack(f"<{split[-1]}I", *flat[-1]))
        data = original[:-44] + suffix[:-1] + bytes([suffix[-1] ^ 1])
    else:
        frames = flat[:-1] if case == "short-window" else flat
        if case == "short-sites":
            frames = [row[:-1] for row in frames]
        metadata = {"fixed_sites": False} if case == "variable-sites" else {"exact": False} if case == "approximate" else {}
        data, _ = trace_bytes(run_id, frames, metadata=metadata)
    path = files.path(f"{run_id}.cltr" if case == "approximate" else f"{case}.cltr", data)
    for mode, flag in SCORERS.items():
        receipt_name = f"{run_id}.{mode}" if case == "approximate" else f"{case}.{mode}"
        result = files.call(receipt_name, "eval", flag, *split, path)
        if case in FAILURES:
            require(result["status"] == "exited" and result["returncode"] == 1
                    and not result["stdout"] and FAILURES[case] in result["stderr"], f"{mode} accepted invalid trace")
        else:
            row = csv_row(result)
            if case in UNAVAILABLE:
                require((row["status"], row["reason"]) == UNAVAILABLE[case], f"{mode} reported incorrect availability")
                relevant = (value for key, value in row.items() if key.endswith(("_bits", "occurrences")))
                require(not any(relevant), f"{mode} emitted a cost for unavailable data")
            else:
                require(row["exact"] == "false", f"{mode} lost precision metadata")
                if files.launch:
                    write_json(path.with_suffix(f".{mode}.json"), result | {"trace_sha256": digest(data)})
    if case == "approximate":
        try:
            score(files.directory, run_id, data, core, split, None, 20)
        except ValueError as error:
            require("does not bind to the exact fixture split" in str(error), "unexpected approximate-input handling")
        else:
            raise ValueError("candidate accepted approximate data")


def check_group(directory, tools, launch, config, core, parent, scale, mode, i):
    group = f"{scale['name']}-{i:03}"
    directory = directory / group
    if launch:
        directory.mkdir()
    files = Receipts(directory, tools, launch)
    seed = digest(f"{config['protocol']}\n{mode}\n{group}\n".encode())
    population = parent["population"] | {"slots": scale["slots"], "early_motif_slots": scale["first_motif_slots"]}
    sites = scale["sites"]
    split = tuple(core["split"][key] for key in ("train", "guard", "test")) + (sites,)
    fixture = parent | {"population": population, "split": core["split"] | {"sites": sites}}
    sources = matched_traces(seed, group, fixture)
    labels, anchors = fixture_layout(FrameRandom(seed), population)
    a = tuple(labels)
    probes = tuple(i for i in range(scale["slots"]) if i not in anchors)
    shape = (sum(split[:3]), scale["slots"], len(a))
    cutoff = Fraction(*parent["decision"]["tail_cutoff"])
    checks = []

    def check(family, name, action):
        try:
            result = action()
        except (KeyError, OSError, ValueError, TypeError) as error:
            checks.append({"family": family, "case": name, "passed": False, "reason": str(error)})
        else:
            checks.append({"family": family, "case": name, "passed": True, "evidence": result})

    for condition, data in sources.items():
        run_id = f"{group}-{condition}"
        plain = files.path(f"{run_id}.cltr", data)
        frames = tuple(read_frames(directory, run_id, digest(data), shape))
        flat = [tuple(symbol for slot in frame for symbol in slot) for frame in frames]
        plain_ordinals = {str(i): str(i) for i in range(len(frames))}
        varied = () if condition == "repeat" else probes

        def evaluate(label, path, observations=frames, anchor=a, ordinals=plain_ordinals, inverse=None):
            return evaluation(files, f"{condition}-{label}", path, observations, split, anchor, varied, condition,
                              cutoff, ordinals, inverse)

        reference = {}

        def reference_score():
            reference.update(evaluate("plain", plain))
            decision = reference["support"]
            require(condition != "diversify" or decision["plant_detected"], "planted reference pair was missed")
            require(condition != "repeat" or decision["anchor_only"], "repetition reference lacks its first motif")
            return {"digest": digest(json.dumps(reference, sort_keys=True).encode()),
                    "selection": decision["selected"], "trace_sha256": digest(data)}

        check("reference", condition, reference_score)

        def compare(logical, transformed):
            require(bool(reference) and logical == reference, "normalized scores, definitions or support differ")
            return {"trace_sha256": digest(transformed)}

        for name in config["relabelings"]:
            def relabeled():
                rename = RENAME[name]
                mapped = [tuple(map(rename, row)) for row in flat]
                inverse = {y: x for row, mapped_row in zip(flat, mapped, strict=True)
                           for x, y in zip(row, mapped_row, strict=True)}
                changed, ordinals = trace_bytes(run_id, mapped)
                require(changed != data, "relabeling left the wire trace unchanged")
                path = files.path(f"{condition}-{name}.cltr", changed)
                slots = tuple(tuple(row[j:j+7] for j in range(0, sites, 7)) for row in mapped)
                return compare(evaluate(name, path, slots, tuple(map(rename, a)), ordinals, inverse), changed)

            check("F11", f"{condition}/{name}", relabeled)

        def common_view():
            spec = config["lattice"]
            payload = [lattice_payload(row, spec["rows"], spec["entity_id_start"], spec["entity_id_stride"])
                       for row in flat]
            native_data, _ = trace_bytes(run_id, payload, metadata={"encoding": "fixture-graph", "fixed_sites": False}, kind=4)
            native = files.path(f"{condition}-native.cltr", native_data)
            projected = directory / f"{condition}-common.cltr"
            result = files.call(f"{condition}-project", "core", "--project-g1-lattice", native, projected, sites // spec["rows"])
            require(result["status"] == "exited" and result["returncode"] == 0, "native lattice projection failed")
            projected_data = projected.read_bytes()
            require(semantic_wire(projected_data) == semantic_wire(data), "common view differs from dense observations")
            return compare(evaluate("common", projected), projected_data) | {"native_sha256": digest(native_data)}

        check("F12", condition, common_view)

        for layout in config["transport"]:
            def transport():
                transformed, ordinals = trace_bytes(run_id, flat, framing=layout)
                require(transformed != data and ordinals != plain_ordinals, "transport did not vary wire positions")
                path = files.path(f"{condition}-{layout}.cltr", transformed)
                return compare(evaluate(layout, path, ordinals=ordinals), transformed)

            check("F23", f"{condition}/{layout}", transport)

        if condition == "diversify":
            def cached():
                uncached = files.call("tier0-uncached", "eval", plain)
                cache = directory / "histogram-cache"
                for visit in ("populate", "read"):
                    receipt = files.call(f"tier0-{visit}", "eval", "--cache-dir", cache, plain)
                    require(receipt["status"] == uncached["status"] == "exited"
                            and receipt["returncode"] == uncached["returncode"] == 0
                            and receipt["stdout"] == uncached["stdout"]
                            and receipt["stderr"].startswith("symbol_histogram_cache "),
                            f"Tier-0 cache {visit} differs")
                return {"csv_sha256": digest(uncached["stdout"].encode())}

            check("F23", "tier0-cache", cached)
            for case in config["availability"]:
                check("F19", case, lambda: availability(files, case, f"{run_id}-{case}", data, split, flat, core))
    return {"group": group, "sites": sites, "checks": checks}


def panel(mode, output, inputs=None):
    config = json.loads(PROTOCOL.read_bytes())
    _, parent, core, _, repair = design(ROOT / config["scale_calibration"])
    repaired = {scale["name"]: scale for scale in repair["scales"]}
    scales = [repaired.get(scale["name"], scale) for scale in design()[3].values()]
    require([scale["sites"] for scale in scales] == config["scales"]
            and tuple(config["conditions"]) == CONDITIONS and tuple(config["relabelings"]) == tuple(RENAME)
            and tuple(config["transport"]) == ("grouped", "fragmented")
            and set(config["availability"]) == set(FAILURES) | set(UNAVAILABLE) | {"approximate"},
            "registered inputs differ from fixture definitions")
    size = config["smoke_groups_per_scale" if mode == "smoke" else "groups_per_scale"]
    slots = [(scale, i) for scale in scales for i in range(size)]
    tools = {name: (output / name).resolve() for name in ("eval", "core")}
    if inputs:
        output.mkdir()
        for name, executable in tools.items():
            shutil.copy2(inputs[name], executable)
    manifest = {"protocol_sha256": digest(PROTOCOL.read_bytes()), "mode": mode, "scales": scales,
                "scale_repair_protocol_sha256": repair["protocol_sha256"],
                "tools_sha256": {key: digest(path.read_bytes()) for key, path in tools.items()}}
    if inputs:
        write_json(output / "manifest.json", manifest)
    else:
        require(json.loads((output / "manifest.json").read_bytes()) == manifest, "archive manifest differs")

    def visit(slot):
        scale, index = slot
        return check_group(output, tools, bool(inputs), config, core, parent, scale, mode, index)

    with ThreadPoolExecutor(max_workers=3) as workers:
        rows = list(workers.map(visit, slots))
    counts = Counter(check["family"] for row in rows for check in row["checks"] if check["passed"])
    failures = [{"group": row["group"], **check} for row in rows for check in row["checks"] if not check["passed"]]
    report = manifest | {"groups": len(rows), "passed_counts": dict(counts), "failures": failures,
                         "checked": sum(len(row["checks"]) for row in rows), "passed": not failures,
                         "ledger_sha256": digest(json.dumps(rows, sort_keys=True).encode())}
    if inputs:
        write_json(output / "ledger.json", rows)
        write_json(output / "report.json", report)
    else:
        require(json.loads((output / "ledger.json").read_bytes()) == rows
                and json.loads((output / "report.json").read_bytes()) == report, "audit differs from archived report")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("smoke", "run", "audit"):
        command = sub.add_parser(action)
        command.add_argument("output", type=Path)
        if action != "audit":
            command.add_argument("--eval", type=Path, required=True)
            command.add_argument("--core", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "audit":
            mode = json.loads((args.output / "manifest.json").read_bytes())["mode"]
            require(mode in ("smoke", "run"), "invalid archive mode")
            result = panel(mode, args.output)
        else:
            result = panel(args.action, args.output, {"eval": args.eval, "core": args.core})
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
