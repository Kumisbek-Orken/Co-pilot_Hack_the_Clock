from __future__ import annotations

from itertools import product

from backend.models import (
    DeferredPoint,
    PlanRequest,
    PlanResponse,
    PlanSummary,
    Point,
    Truck,
    TruckPlan,
)


def _is_urgent(point: Point) -> bool:
    return point.fill_pct >= 85


def _completion_totals(truck: Truck, points_by_id: dict[str, Point]) -> tuple[float, float]:
    completed = [points_by_id[point_id] for point_id in truck.completed_ids]
    return (
        sum(point.mass_kg for point in completed),
        sum(point.time_min for point in completed),
    )


def _single_deferred_reason(
    point: Point, remaining_mass: float, remaining_time: float, limit_exceeded: bool
) -> str:
    if limit_exceeded:
        return "Добавление заблокировано из-за превышения лимита."
    mass_fails = point.mass_kg > remaining_mass
    time_fails = point.time_min > remaining_time
    if mass_fails and time_fails:
        return "Недостаточно остатка массы и времени."
    if mass_fails:
        return "Недостаточно оставшейся массы."
    if time_fails:
        return "Недостаточно оставшегося времени."
    return "Точка не вошла в выбранный план."


def _dual_deferred_reason(point: Point, truck_plans: list[dict]) -> str:
    available = [truck for truck in truck_plans if not truck["limit_exceeded"]]
    if not available:
        return "Добавление заблокировано из-за превышения лимита."

    failed_mass = []
    failed_time = []
    for truck in available:
        mass_fails = point.mass_kg > truck["remaining_mass_kg"]
        time_fails = point.time_min > truck["remaining_time_min"]
        failed_mass.append(mass_fails)
        failed_time.append(time_fails)
        if not mass_fails and not time_fails:
            return "Точка не вошла в выбранный совместный план."

    if all(failed_mass) and all(failed_time):
        return "Недостаточно остатка массы и времени."
    if all(failed_mass):
        return "Недостаточно оставшейся массы."
    if all(failed_time):
        return "Недостаточно оставшегося времени."
    return "Недостаточно остатка массы и времени."


def solve_plan(request: PlanRequest) -> PlanResponse:
    points_by_id: dict[str, Point] = {point.id: point for point in request.points}
    fixed_by_truck = [set(truck.completed_ids) for truck in request.trucks]
    fixed_ids = set().union(*fixed_by_truck)
    free_points = [point for point in request.points if point.id not in fixed_ids]
    spent = [
        _completion_totals(truck, points_by_id)
        for truck in request.trucks
    ]
    limit_exceeded = [
        mass > truck.max_mass_kg or time > truck.max_time_min
        for truck, (mass, time) in zip(request.trucks, spent)
    ]

    if request.mode == "single":
        truck = request.trucks[0]
        spent_mass, spent_time = spent[0]
        selected: list[str] = []
        if not limit_exceeded[0]:
            best_key: tuple | None = None
            for choices in product((False, True), repeat=len(free_points)):
                chosen = [point for point, include in zip(free_points, choices) if include]
                mass = spent_mass + sum(point.mass_kg for point in chosen)
                time = spent_time + sum(point.time_min for point in chosen)
                if mass > truck.max_mass_kg or time > truck.max_time_min:
                    continue
                ids = tuple(sorted(point.id for point in chosen))
                urgent = sum(_is_urgent(point) for point in chosen)
                key = (
                    -urgent,
                    -mass,
                    time,
                    tuple(sorted(set(ids) | fixed_by_truck[0])),
                )
                if best_key is None or key < best_key:
                    best_key = key
                    selected = list(ids)

        all_ids = sorted(fixed_by_truck[0] | set(selected))
        used_mass = spent_mass + sum(points_by_id[point_id].mass_kg for point_id in selected)
        used_time = spent_time + sum(points_by_id[point_id].time_min for point_id in selected)
        truck_output = _truck_output(
            truck, fixed_by_truck[0], selected, used_mass, used_time, limit_exceeded[0], points_by_id
        )
        deferred = [
            DeferredPoint(
                id=point.id,
                name=point.name,
                is_urgent=_is_urgent(point),
                reason=_single_deferred_reason(
                    point,
                    truck_output["remaining_mass_kg"],
                    truck_output["remaining_time_min"],
                    limit_exceeded[0],
                ),
            )
            for point in request.points
            if point.id not in all_ids
        ]
        return _response([truck_output], deferred, points_by_id)

    return _solve_dual(request, points_by_id, free_points, fixed_by_truck, spent, limit_exceeded)


def _solve_dual(
    request: PlanRequest,
    points_by_id: dict[str, Point],
    free_points: list[Point],
    fixed_by_truck: list[set[str]],
    spent: list[tuple[float, float]],
    limit_exceeded: list[bool],
) -> PlanResponse:
    best_key: tuple | None = None
    best_assignment: list[list[str]] = [[], []]
    eligible = [
        index
        for index in range(len(request.trucks))
        if not limit_exceeded[index]
    ]

    for choices in product((0, 1, 2), repeat=len(free_points)):
        assigned: list[list[str]] = [[], []]
        for point, choice in zip(free_points, choices):
            if choice and choice - 1 in eligible:
                assigned[choice - 1].append(point.id)

        used_mass = [
            spent[index][0]
            + sum(points_by_id[point_id].mass_kg for point_id in assigned[index])
            for index in range(2)
        ]
        used_time = [
            spent[index][1]
            + sum(points_by_id[point_id].time_min for point_id in assigned[index])
            for index in range(2)
        ]
        if any(
            not limit_exceeded[index]
            and (
                used_mass[index] > request.trucks[index].max_mass_kg
                or used_time[index] > request.trucks[index].max_time_min
            )
            for index in range(2)
        ):
            continue

        all_ids = [
            fixed_by_truck[index] | set(assigned[index])
            for index in range(2)
        ]
        total_urgent = sum(
            _is_urgent(points_by_id[point_id])
            for truck_ids in all_ids
            for point_id in truck_ids
        )
        total_mass = sum(used_mass)
        total_time = sum(used_time)
        lexical_assignment = tuple(tuple(sorted(ids)) for ids in all_ids)
        key = (-total_urgent, -total_mass, total_time, lexical_assignment)
        if best_key is None or key < best_key:
            best_key = key
            best_assignment = [sorted(ids) for ids in assigned]

    truck_outputs = []
    for index, truck in enumerate(request.trucks):
        used_mass = spent[index][0] + sum(
            points_by_id[point_id].mass_kg for point_id in best_assignment[index]
        )
        used_time = spent[index][1] + sum(
            points_by_id[point_id].time_min for point_id in best_assignment[index]
        )
        truck_outputs.append(
            _truck_output(
                truck,
                fixed_by_truck[index],
                best_assignment[index],
                used_mass,
                used_time,
                limit_exceeded[index],
                points_by_id,
            )
        )

    planned_ids = {
        point_id
        for truck in truck_outputs
        for point_id in truck["all_ids"]
    }
    deferred = [
        DeferredPoint(
            id=point.id,
            name=point.name,
            is_urgent=_is_urgent(point),
            reason=_dual_deferred_reason(point, truck_outputs),
        )
        for point in request.points
        if point.id not in planned_ids
    ]
    return _response(truck_outputs, deferred, points_by_id)


def _truck_output(
    truck: Truck,
    completed_ids: set[str],
    planned_ids: list[str],
    used_mass: float,
    used_time: float,
    limit_exceeded: bool,
    points_by_id: dict[str, Point],
) -> dict:
    all_ids = sorted(completed_ids | set(planned_ids))
    return {
        "id": truck.id,
        "name": truck.name,
        "max_mass_kg": truck.max_mass_kg,
        "max_time_min": truck.max_time_min,
        "completed_ids": sorted(completed_ids),
        "planned_ids": sorted(planned_ids),
        "all_ids": all_ids,
        "used_mass_kg": used_mass,
        "used_time_min": used_time,
        "remaining_mass_kg": max(0.0, truck.max_mass_kg - used_mass),
        "remaining_time_min": max(0.0, truck.max_time_min - used_time),
        "urgent_count": sum(_is_urgent(points_by_id[point_id]) for point_id in all_ids),
        "limit_exceeded": limit_exceeded,
        "mass_excess_kg": max(0.0, used_mass - truck.max_mass_kg),
        "time_excess_min": max(0.0, used_time - truck.max_time_min),
    }


def _response(
    truck_outputs: list[dict],
    deferred: list[DeferredPoint],
    points_by_id: dict[str, Point],
) -> PlanResponse:
    total_ids = {
        point_id
        for truck in truck_outputs
        for point_id in truck["all_ids"]
    }
    total_mass = sum(truck["used_mass_kg"] for truck in truck_outputs)
    total_time = sum(truck["used_time_min"] for truck in truck_outputs)
    is_empty = not total_ids
    return PlanResponse(
        summary=PlanSummary(
            urgent_count=sum(
                _is_urgent(points_by_id[point_id]) for point_id in total_ids
            ),
            total_mass_kg=total_mass,
            total_time_min=total_time,
            is_empty=is_empty,
            empty_reason=(
                "Ни одна точка не помещается в доступные лимиты смены."
                if is_empty
                else None
            ),
        ),
        trucks=[TruckPlan(**truck) for truck in truck_outputs],
        deferred=deferred,
    )