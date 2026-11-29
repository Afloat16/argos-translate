"""Bounded combination of independently scored translation alternatives."""

from __future__ import annotations

import heapq
from typing import NamedTuple


class _HypothesisPath(NamedTuple):
    score: float
    previous: _HypothesisPath | None
    index: int


def _best_hypothesis_combinations(
    scores: list[list[float]], num_hypotheses: int
) -> list[tuple[list[int], float]]:
    """Select the best combined scores without expanding the full product.

    Keep at most num_hypotheses paths after each sentence or paragraph. A
    discarded path cannot improve its rank when the same suffix choices are
    available to every path. Linked paths avoid copying a growing prefix at
    every step.
    """
    if not scores:
        return [([], 0.0) for _ in range(num_hypotheses)]
    paths = [_HypothesisPath(0.0, None, -1)]
    for group in scores:
        paths = heapq.nlargest(
            num_hypotheses,
            (
                _HypothesisPath(path.score + score, path, index)
                for path in paths
                for index, score in enumerate(group)
            ),
            key=lambda path: path.score,
        )
    combinations = []
    for path in paths:
        score = path.score
        indices = []
        while path.previous is not None:
            indices.append(path.index)
            path = path.previous
        combinations.append((indices[::-1], score))
    return combinations
