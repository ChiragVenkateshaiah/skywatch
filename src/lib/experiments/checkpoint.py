"""Which fits are left, and the guard that stops two data builds from being mixed."""

from __future__ import annotations

from collections.abc import Iterable


def all_fits(n_folds: int, arms: Iterable[str], seeds: Iterable[int]) -> list[tuple[int, str, int]]:
    seeds = list(seeds)
    arms = list(arms)
    return [(k, arm, seed) for k in range(n_folds) for arm in arms for seed in seeds]


def pending(fits: list[tuple[int, str, int]], done: set[tuple[int, str, int]]) -> list[tuple[int, str, int]]:
    return [f for f in fits if f not in done]


def check_data(prior_data_rows: set[int], data_rows: int) -> None:
    """Refuse to continue when the saved fits were made on a different number of rows."""
    if not prior_data_rows <= {data_rows}:
        raise ValueError(f"the checkpoint was written for {sorted(prior_data_rows)} rows, now {data_rows}: "
                         "the data changed; drop the results table to start again")
