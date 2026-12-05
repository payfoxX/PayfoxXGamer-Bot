from __future__ import annotations

from dataclasses import replace

from .math_models import LegResult, score_slip


def weak_leg_names(
    legs: list[LegResult],
    max_legs: int,
    prematch_min_edge: float,
    live_min_edge: float,
) -> list[str]:
    weak: list[str] = []
    for leg in legs:
        passes_edge = leg.edge is not None and (
            leg.edge >= live_min_edge
            if leg.status.lower().startswith("live")
            else leg.edge >= prematch_min_edge
        )
        if (
            not leg.data_complete
            or leg.status == "Finished"
            or (leg.minute is not None and leg.minute > 80)
            or not passes_edge
        ):
            weak.append(leg.match)

    if len(legs) - len(set(weak)) > max_legs:
        keep = []
        removable = [leg for leg in legs if leg.match not in set(weak)]
        removable.sort(key=lambda leg: leg.edge if leg.edge is not None else -1)
        keep_count = max_legs
        keep = set(
            leg.match
            for leg in removable[-keep_count:]
        )
        weak.extend(
            leg.match
            for leg in legs
            if leg.match not in set(weak) and leg.match not in keep
        )
    return list(dict.fromkeys(weak))


def verify_rescan(
    legs: list[LegResult],
    max_legs: int,
    prematch_min_edge: float,
    live_min_edge: float,
) -> tuple[int, str]:
    return score_slip(legs, max_legs, prematch_min_edge, live_min_edge)
