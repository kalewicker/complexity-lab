"""Exact selectable residual code for frozen composition references."""

from collections import Counter
from math import comb


def gamma(value):
    digits = format(value, "b")
    return "0" * (len(digits) - 1) + digits


def gamma_bits(value):
    return 2 * value.bit_length() - 1


def arrangements(counts):
    total, result = 0, 1
    for count in counts:
        total += count
        result *= comb(total, count)
    return result


def layout(histogram, width):
    """Return the residual bit count, chosen family, and enumerative rank width."""
    counts = [count for count in histogram.values() if count]
    n = sum(counts)
    header = gamma_bits(n + 1)
    fixed = header + width * n
    rank_width = (arrangements(counts) - 1).bit_length()
    enumerative = (header + gamma_bits(len(counts) + 1) + width * len(counts)
                   + sum(gamma_bits(count) for count in counts) + rank_width)
    return 1 + min(fixed, enumerative), enumerative < fixed, rank_width


def lex_rank(tokens, histogram):
    counts = dict(sorted(histogram.items()))
    size, rank = len(tokens), 0
    ways = arrangements(counts.values())
    for token in tokens:
        before = sum(count for label, count in counts.items() if label < token)
        rank += ways * before // size
        ways = ways * counts[token] // size
        counts[token] -= 1
        size -= 1
    return rank


def encode(tokens, width):
    histogram = Counter(tokens)
    length, enumerative, rank_width = layout(histogram, width)
    header = gamma(len(tokens) + 1)
    if enumerative:
        model = "".join(format(label, f"0{width}b") + gamma(count)
                        for label, count in sorted(histogram.items()))
        payload = format(lex_rank(tokens, histogram), f"0{rank_width}b") if rank_width else ""
        result = "1" + header + gamma(len(histogram) + 1) + model + payload
    else:
        result = "0" + header + "".join(format(label, f"0{width}b") for label in tokens)
    if len(result) != length:
        raise ValueError("residual code length disagrees with its accounting")
    return result


def unrank(counts, size, ways, rank):
    tokens = []
    for remaining in range(size, 0, -1):
        for label, count in counts.items():
            block = ways * count // remaining
            if rank < block:
                tokens.append(label)
                ways = block
                counts[label] -= 1
                break
            rank -= block
    return tokens


def decode(take, gamma_value, width, dictionary_size, limit):
    enumerative = take(1)
    size = gamma_value() - 1
    if size > limit:
        raise ValueError("residual token count exceeds the code limit")
    if not enumerative:
        return [take(width) for _ in range(size)]
    occupied = gamma_value() - 1
    if occupied > min(size, dictionary_size):
        raise ValueError("invalid residual histogram size")
    counts = {}
    previous = -1
    for _ in range(occupied):
        label, count = take(width), gamma_value()
        if not previous < label < dictionary_size:
            raise ValueError("unordered or missing residual reference")
        counts[label] = count
        previous = label
    if sum(counts.values()) != size:
        raise ValueError("residual histogram does not match the token count")
    ways = arrangements(counts.values())
    rank_width = (ways - 1).bit_length()
    rank = take(rank_width) if rank_width else 0
    if rank >= ways:
        raise ValueError("residual rank exceeds its histogram")
    return unrank(counts, size, ways, rank)
