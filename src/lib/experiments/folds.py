"""Leave-days-out folds."""

from __future__ import annotations


def day_folds(days: list[str], k: int) -> list[list[str]]:
    """k lists of held-out days: the sorted days dealt out in turn, each day in exactly one fold."""
    return [sorted(days)[i::k] for i in range(k)]


def pair_folds(pairs: dict[str, str], k: int) -> list[list[str]]:
    """Like `day_folds` over the keys of `pairs`, each key held out with its matched day (e.g. a fog
    day with a clear day of the same month), so a pair is never split across train and test."""
    return [[d for key in sorted(pairs)[i::k] for d in (key, pairs[key])] for i in range(k)]
