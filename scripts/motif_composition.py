"""Fit and score a supplied categorical composition chain over frozen motifs."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import composition_residual
from composition_residual import gamma
from motif_history import MODEL, categorical_definition, integer


INPUT_SCHEMA = "categorical.motif_composition_chain.v1"
CODE = "categorical.frozen_composition_chain.v1"
SELECTABLE_CODE = "categorical.frozen_composition_select_residual.v1"
TOKEN_LIMIT = 4096


def dictionary_bits(rules, width):
    return len(gamma(len(rules) + 1)) + sum(len(gamma(len(rule))) + width * len(rule) for rule in rules)


def token_bits(count, width):
    return len(gamma(count + 1)) + width * count


def residual_bits(tokens, width, selectable):
    if selectable:
        return composition_residual.layout(Counter(tokens), width)[0]
    return token_bits(len(tokens), width)


def encode(rules, tokens, width, selectable=False):
    def references(entries):
        return "".join(format(item, f"0{width}b") for item in entries)

    definitions = "".join(gamma(len(rule)) + references(rule) for rule in rules)
    payload = composition_residual.encode(tokens, width) if selectable else gamma(len(tokens) + 1) + references(tokens)
    return gamma(len(rules) + 1) + definitions + payload


def decode(bits, leaf_count, width, selectable=False):
    cursor = 0

    def take(size):
        nonlocal cursor
        field = bits[cursor:cursor + size]
        if len(field) != size:
            raise ValueError("truncated composition code")
        cursor += size
        return int(field, 2)

    def gamma_value():
        zeros = 0
        while take(1) == 0:
            zeros += 1
        return (1 << zeros) + (take(zeros) if zeros else 0)

    def expand(indices):
        values = []
        for index in indices:
            if index >= len(definitions):
                raise ValueError("invalid forward or missing composition reference")
            if len(values) + len(definitions[index]) > TOKEN_LIMIT:
                raise ValueError("expanded composition exceeds the registered token limit")
            values.extend(definitions[index])
        return values

    definitions = [[leaf] for leaf in range(leaf_count)]
    for _ in range(gamma_value() - 1):
        arity = gamma_value()
        if not 2 <= arity <= 4 or len(definitions) >= 2**width:
            raise ValueError("invalid composition rule in code")
        definitions.append(expand(take(width) for _ in range(arity)))
    if selectable:
        references = composition_residual.decode(take, gamma_value, width, len(definitions), TOKEN_LIMIT)
    else:
        references = (take(width) for _ in range(gamma_value() - 1))
    stream = expand(references)
    if cursor != len(bits):
        raise ValueError("trailing composition code bits")
    return stream


def replace(tokens, pattern, code):
    compact = []
    hits = position = 0
    while position < len(tokens):
        if tuple(tokens[position:position + len(pattern)]) == pattern:
            compact.append(code)
            position += len(pattern)
            hits += 1
        else:
            compact.append(tokens[position])
            position += 1
    return compact, hits


def read_design(data):
    width = data["reference_bits"]
    if (data["schema"] != INPUT_SCHEMA or data["leaf_model"] != MODEL
            or not integer(width, 1) or width > 8):
        raise ValueError("invalid composition schema, leaf model, or reference width")
    leaves, candidates = data["leaves"], data["candidates"]
    if not leaves or len(leaves) + len(candidates) > 2**width:
        raise ValueError("frozen dictionary exceeds its reference capacity")
    codes, expansions, depths = {}, {}, {}
    for leaf in leaves:
        name, pattern = leaf["name"], leaf["pattern"]
        identity, bits = categorical_definition(pattern)
        if not isinstance(name, str) or not name or name in codes or tuple(pattern) in expansions.values():
            raise ValueError("duplicate or invalid frozen leaf")
        if leaf["id"] != identity or leaf["definition_bits"] != bits:
            raise ValueError("leaf differs from its frozen motif identity or definition cost")
        codes[name], expansions[name], depths[name] = len(codes), tuple(pattern), 1
    predecessor = None
    for candidate in candidates:
        name, children = candidate["name"], candidate["children"]
        if (not isinstance(name, str) or not name or name in expansions or not isinstance(children, list)
                or not 1 <= len(children) <= 4 or any(child not in expansions for child in children)):
            raise ValueError("invalid, duplicate, or forward composition reference")
        if predecessor is not None and predecessor not in children:
            raise ValueError("each composition must depend on the preceding candidate")
        expansions[name] = tuple(label for child in children for label in expansions[child])
        if len(expansions[name]) > TOKEN_LIMIT:
            raise ValueError("expanded motif exceeds the registered token limit")
        depths[name] = 1 + max(depths[child] for child in children)
        predecessor = name
    return width, codes, expansions, depths


def read_tokens(data, key, codes):
    values = data[key]
    if not isinstance(values, list) or not values or len(values) > TOKEN_LIMIT:
        raise ValueError("expected a nonempty bounded frozen-motif stream")
    return [codes[value] for value in values]


def encoded_summary(rules, tokens, width, original, leaves, selectable):
    payload = encode(rules, tokens, width, selectable)
    if decode(payload, leaves, width, selectable) != original:
        raise ValueError("fitted composition code did not reconstruct its input")
    bits = dictionary_bits(rules, width) + residual_bits(tokens, width, selectable)
    if len(payload) != bits:
        raise ValueError("encoded length differs from measured composition cost")
    return {"bits": bits, "sha256": sha256(payload.encode("ascii")).hexdigest(), "tokens": len(tokens)}


def score(data, selectable=False):
    width, codes, expansions, depths = read_design(data)
    leaves = len(codes)
    training = original_train = read_tokens(data, "training", codes)
    heldout = original_test = read_tokens(data, "heldout", codes)
    accepted_expansions = {expansions[name] for name in codes}
    base_test = dictionary_bits([], width) + residual_bits(heldout, width, selectable)
    supported_test = base_test
    rules, rows = [], []
    supported_depth = 1
    supported_gain = 0
    for candidate in data["candidates"]:
        name, children = candidate["name"], candidate["children"]
        row = {"name": name, "children": children, "raw_depth": depths[name]}
        rows.append(row)
        if len(children) == 1:
            row["status"] = "singleton_wrapper"
            continue
        if any(child not in codes for child in children):
            row["status"] = "untrained_child"
            continue
        if expansions[name] in accepted_expansions:
            row["status"] = "duplicate_expansion"
            continue

        parts = tuple(codes[child] for child in children)
        proposed = rules + [parts]
        increment = dictionary_bits(proposed, width) - dictionary_bits(rules, width)
        train_new, train_hits = replace(training, parts, len(codes))
        train_gain = residual_bits(training, width, selectable) - residual_bits(train_new, width, selectable) - increment
        row.update(model_bits=increment, train_hits=train_hits, train_gain_bits=train_gain)
        if train_gain <= 0:
            row["status"] = "no_training_gain"
            continue

        test_new, test_hits = replace(heldout, parts, len(codes))
        test_gain = residual_bits(heldout, width, selectable) - residual_bits(test_new, width, selectable) - increment
        row.update(test_hits=test_hits, test_gain_bits=test_gain)
        row["status"] = "no_heldout_gain" if test_gain <= 0 else "unsupported_predecessor"
        if supported_depth == depths[name] - 1 and test_gain > 0:
            row["status"] = "supported"
            supported_depth = depths[name]
            supported_gain += test_gain
            supported_test = dictionary_bits(proposed, width) + residual_bits(test_new, width, selectable)

        accepted_expansions.add(expansions[name])
        codes[name] = len(codes)
        rules, training, heldout = proposed, train_new, test_new

    if base_test - supported_test != supported_gain:
        raise ValueError("supported marginal gains do not reconcile")
    return {"code": SELECTABLE_CODE if selectable else CODE,
            "raw_depth": max(depths.values()), "trained_depth": 1 + len(rules),
            "supported_depth": supported_depth, "supported_gain_bits": supported_gain,
            "base_heldout_bits": base_test, "supported_heldout_bits": supported_test, "rules": rows,
            "training_code": encoded_summary(rules, training, width, original_train, leaves, selectable),
            "heldout_code": encoded_summary(rules, heldout, width, original_test, leaves, selectable)}


def adjacent_pairs(tokens):
    """Count disjoint matches separately for each ordered pair."""
    counts, next_position = {}, {}
    for index, pair in enumerate(zip(tokens, tokens[1:])):
        if index >= next_position.get(pair, 0):
            counts[pair] = counts.get(pair, 0) + 1
            next_position[pair] = index + 2
    return counts


def discover(data, max_rules, selectable=False):
    if data["candidates"]:
        raise ValueError("discovery requires an empty candidate list")
    width, codes, leaf_expansions, _ = read_design(data)
    if not integer(max_rules, 0) or len(codes) + max_rules > 2**width:
        raise ValueError("discovery rule budget exceeds reference capacity")
    names = list(codes)
    expansions = [leaf_expansions[name] for name in names]
    known = set(expansions)
    tokens = read_tokens(data, "training", codes)
    candidates, rules, rounds = [], [], []
    for _ in range(max_rules):
        gains = {}
        before = dictionary_bits(rules, width) + residual_bits(tokens, width, selectable)
        histogram = Counter(tokens) if selectable else None
        for pair, hits in adjacent_pairs(tokens).items():
            if rules and len(names) - 1 not in pair:
                continue
            a, b = pair
            expansion = expansions[a] + expansions[b]
            if expansion in known or len(expansion) > TOKEN_LIMIT:
                continue
            if histogram is None:
                after_payload = token_bits(len(tokens) - hits, width)
            else:
                merged = histogram.copy()
                merged[a] -= hits
                merged[b] -= hits
                merged[len(names)] = hits
                after_payload = composition_residual.layout(merged, width)[0]
            after = dictionary_bits(rules + [pair], width) + after_payload
            gains[pair] = before - after
        if not gains:
            break
        winner = max(gains, key=gains.get)
        if gains[winner] <= 0:
            break
        code = len(names)
        name = f"composition-{code}"
        while name in names:
            name += "-"
        children = [names[child] for child in winner]
        candidates.append({"name": name, "children": children})
        rounds.append({"eligible_pairs": len(gains), "train_gain_bits": gains[winner]})
        tokens, _ = replace(tokens, winner, code)
        rules.append(winner)
        a, b = winner
        expansions.append(expansions[a] + expansions[b])
        known.add(expansions[-1])
        names.append(name)
    report = score(data | {"candidates": candidates}, selectable)
    return report | {"discovery": {"max_rules": max_rules, "rounds": rounds,
                                   "stop": "rule_budget" if len(rules) == max_rules else "no_positive_candidate"}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--discover", type=int, metavar="MAX_RULES")
    parser.add_argument("--select-residual", action="store_true", help="charge for choosing fixed-width or enumerative residuals")
    args = parser.parse_args()
    try:
        data = json.loads(args.fixture.read_bytes())
        report = (score(data, args.select_residual) if args.discover is None else
                  discover(data, args.discover, args.select_residual))
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
