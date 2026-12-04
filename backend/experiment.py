from __future__ import annotations

import csv
import json
import sys
import time
from copy import deepcopy
from itertools import product
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.models import PlanRequest, Point, Truck
from backend.solver import solve_plan


SHIFTS_PATH = ROOT / "data" / "experiment_shifts.json"
CSV_PATH = ROOT / "data" / "experiment_results.csv"
JSON_PATH = ROOT / "data" / "experiment_results.json"
MODES = ("A", "B", "C")


def _urgent(point: Point) -> bool:
    return point.fill_pct >= 85


def _totals(
    assignments: dict[str, set[str]], points_by_id: dict[str, Point]
) -> dict[str, float | int]:
    ids = set().union(*assignments.values())
    return {
        "urgent_count": sum(_urgent(points_by_id[point_id]) for point_id in ids),
        "total_mass_kg": sum(points_by_id[point_id].mass_kg for point_id in ids),
        "total_time_min": sum(points_by_id[point_id].time_min for point_id in ids),
    }


def _result(
    trucks: list[Truck],
    assignments: dict[str, set[str]],
    completed: dict[str, set[str]],
    points_by_id: dict[str, Point],
) -> dict[str, Any]:
    planned = {
        truck.id: sorted(assignments[truck.id] - completed[truck.id])
        for truck in trucks
    }
    all_assignments = {
        truck.id: sorted(assignments[truck.id])
        for truck in trucks
    }
    totals = _totals(assignments, points_by_id)
    return {
        "planned_ids": planned,
        "assignments": all_assignments,
        **totals,
    }


def _mode_a(
    points: list[Point], trucks: list[Truck]
) -> dict[str, Any]:
    points_by_id = {point.id: point for point in points}
    assignments = {truck.id: set(truck.completed_ids) for truck in trucks}
    completed = {truck.id: set(truck.completed_ids) for truck in trucks}
    spent = {
        truck.id: (
            sum(points_by_id[point_id].mass_kg for point_id in assignments[truck.id]),
            sum(points_by_id[point_id].time_min for point_id in assignments[truck.id]),
        )
        for truck in trucks
    }
    fixed_ids = set().union(*completed.values())

    for point in sorted(points, key=lambda item: item.id):
        if point.id in fixed_ids:
            continue
        for truck in trucks:
            mass, route_time = spent[truck.id]
            if (
                mass + point.mass_kg <= truck.max_mass_kg
                and route_time + point.time_min <= truck.max_time_min
            ):
                assignments[truck.id].add(point.id)
                spent[truck.id] = (mass + point.mass_kg, route_time + point.time_min)
                break

    return _result(trucks, assignments, completed, points_by_id)


def _best_single_route(
    candidates: list[Point],
    truck: Truck,
    completed_ids: set[str],
    points_by_id: dict[str, Point],
) -> set[str]:
    completed_mass = sum(
        points_by_id[point_id].mass_kg for point_id in completed_ids
    )
    completed_time = sum(
        points_by_id[point_id].time_min for point_id in completed_ids
    )
    if (
        completed_mass > truck.max_mass_kg
        or completed_time > truck.max_time_min
    ):
        return set()

    best_key: tuple[Any, ...] | None = None
    best_ids: set[str] = set()
    for choices in product((False, True), repeat=len(candidates)):
        selected = {
            point.id for point, include in zip(candidates, choices) if include
        }
        selected_points = [points_by_id[point_id] for point_id in selected]
        mass = completed_mass + sum(point.mass_kg for point in selected_points)
        route_time = completed_time + sum(
            point.time_min for point in selected_points
        )
        if mass > truck.max_mass_kg or route_time > truck.max_time_min:
            continue
        urgent_count = sum(_urgent(point) for point in selected_points)
        key = (
            -urgent_count,
            -mass,
            route_time,
            tuple(sorted(completed_ids | selected)),
        )
        if best_key is None or key < best_key:
            best_key = key
            best_ids = selected
    return best_ids


def _mode_b(
    points: list[Point], trucks: list[Truck]
) -> dict[str, Any]:
    points_by_id = {point.id: point for point in points}
    by_id = {truck.id: truck for truck in trucks}
    truck_1 = by_id["T1"]
    truck_2 = by_id["T2"]
    completed = {truck.id: set(truck.completed_ids) for truck in trucks}
    assignments = {truck.id: set(truck.completed_ids) for truck in trucks}
    fixed_ids = set().union(*completed.values())
    remaining = [point for point in points if point.id not in fixed_ids]

    truck_2_ids = _best_single_route(
        remaining, truck_2, completed[truck_2.id], points_by_id
    )
    assignments[truck_2.id].update(truck_2_ids)
    remaining = [point for point in remaining if point.id not in truck_2_ids]
    truck_1_ids = _best_single_route(
        remaining, truck_1, completed[truck_1.id], points_by_id
    )
    assignments[truck_1.id].update(truck_1_ids)
    return _result(trucks, assignments, completed, points_by_id)


def _mode_c(request: PlanRequest) -> dict[str, Any]:
    response = solve_plan(request)
    return {
        "planned_ids": {
            truck.id: list(truck.planned_ids) for truck in response.trucks
        },
        "assignments": {
            truck.id: list(truck.all_ids) for truck in response.trucks
        },
        "urgent_count": response.summary.urgent_count,
        "total_mass_kg": response.summary.total_mass_kg,
        "total_time_min": response.summary.total_time_min,
    }


def _oracle(
    points: list[Point], trucks: list[Truck]
) -> dict[str, Any]:
    points_by_id = {point.id: point for point in points}
    completed = {truck.id: set(truck.completed_ids) for truck in trucks}
    fixed_ids = set().union(*completed.values())
    free_points = [point for point in points if point.id not in fixed_ids]
    best_key: tuple[Any, ...] | None = None
    best_assignments: dict[str, set[str]] = {
        truck.id: set(completed[truck.id]) for truck in trucks
    }

    for choices in product(range(len(trucks) + 1), repeat=len(free_points)):
        assignments = {
            truck.id: set(completed[truck.id]) for truck in trucks
        }
        for point, choice in zip(free_points, choices):
            if choice:
                assignments[trucks[choice - 1].id].add(point.id)

        used = {
            truck.id: (
                sum(
                    points_by_id[point_id].mass_kg
                    for point_id in assignments[truck.id]
                ),
                sum(
                    points_by_id[point_id].time_min
                    for point_id in assignments[truck.id]
                ),
            )
            for truck in trucks
        }
        if any(
            used[truck.id][0] > truck.max_mass_kg
            or used[truck.id][1] > truck.max_time_min
            for truck in trucks
        ):
            continue

        metrics = _totals(assignments, points_by_id)
        lexical_assignments = tuple(
            tuple(sorted(assignments[truck.id])) for truck in trucks
        )
        key = (
            -metrics["urgent_count"],
            -metrics["total_mass_kg"],
            metrics["total_time_min"],
            lexical_assignments,
        )
        if best_key is None or key < best_key:
            best_key = key
            best_assignments = assignments

    return _result(trucks, best_assignments, completed, points_by_id)


def _timed(function: Any, *args: Any) -> tuple[dict[str, Any], float]:
    started = time.perf_counter_ns()
    result = function(*args)
    elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
    return result, elapsed_ms


def _check_result(
    result: dict[str, Any], points: list[Point], trucks: list[Truck]
) -> tuple[bool, bool]:
    points_by_id = {point.id: point for point in points}
    seen: list[str] = []
    limits_ok = True
    for truck in trucks:
        assigned = result["assignments"][truck.id]
        seen.extend(assigned)
        mass = sum(points_by_id[point_id].mass_kg for point_id in assigned)
        route_time = sum(points_by_id[point_id].time_min for point_id in assigned)
        limits_ok = limits_ok and (
            mass <= truck.max_mass_kg and route_time <= truck.max_time_min
        )
    return limits_ok, len(seen) == len(set(seen))


def _make_row(
    shift_id: str,
    shift_name: str,
    scenario_id: str,
    run_number: int,
    mode: str,
    state: dict[str, list[str]],
    result: dict[str, Any],
    elapsed_ms: float,
    reference: dict[str, Any],
    reference_ms: float,
    limits_ok: bool,
    unique_ids: bool,
) -> dict[str, Any]:
    return {
        "shift_id": shift_id,
        "shift_name": shift_name,
        "scenario_id": scenario_id,
        "run_number": run_number,
        "mode": mode,
        "completed_state": state,
        "elapsed_ms": round(elapsed_ms, 6),
        "planned_ids": result["planned_ids"],
        "assignments": result["assignments"],
        "urgent_count": result["urgent_count"],
        "total_mass_kg": result["total_mass_kg"],
        "total_time_min": result["total_time_min"],
        "reference_urgent_count": reference["urgent_count"],
        "reference_total_mass_kg": reference["total_mass_kg"],
        "reference_total_time_min": reference["total_time_min"],
        "reference_elapsed_ms": round(reference_ms, 6),
        "matches_reference_urgent": (
            result["urgent_count"] == reference["urgent_count"]
        ),
        "matches_reference_mass": (
            result["total_mass_kg"] == reference["total_mass_kg"]
        ),
        "matches_reference_time": (
            result["total_time_min"] == reference["total_time_min"]
        ),
        "matches_reference_plan": (
            result["assignments"] == reference["assignments"]
        ),
        "limits_ok": limits_ok,
        "unique_point_ids": unique_ids,
    }


def _run_scenario(
    shift: dict[str, Any],
    scenario_id: str,
    run_number: int,
    completed_state: dict[str, list[str]],
    reduce_t2_time: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[Truck], list[Point]]:
    raw_trucks = deepcopy(shift["trucks"])
    for truck in raw_trucks:
        truck["completed_ids"] = list(completed_state.get(truck["id"], []))
        if reduce_t2_time and truck["id"] == "T2":
            truck["max_time_min"] = max(0, truck["max_time_min"] - 5)

    points = [Point(**point) for point in shift["points"]]
    trucks = [Truck(**truck) for truck in raw_trucks]
    request = PlanRequest(mode="dual", points=points, trucks=trucks)
    reference, reference_ms = _timed(_oracle, points, trucks)
    functions = {
        "A": (_mode_a, (points, trucks)),
        "B": (_mode_b, (points, trucks)),
        "C": (_mode_c, (request,)),
    }
    rows = []
    for mode in MODES:
        function, args = functions[mode]
        result, elapsed_ms = _timed(function, *args)
        limits_ok, unique_ids = _check_result(result, points, trucks)
        if not limits_ok or not unique_ids:
            raise AssertionError(
                f"{shift['id']}/{scenario_id}/{mode}: "
                f"limits_ok={limits_ok}, unique_point_ids={unique_ids}"
            )
        rows.append(
            _make_row(
                shift["id"],
                shift["name"],
                scenario_id,
                run_number,
                mode,
                completed_state,
                result,
                elapsed_ms,
                reference,
                reference_ms,
                limits_ok,
                unique_ids,
            )
        )
    return rows, reference, trucks, points


def _write_results(rows: list[dict[str, Any]]) -> None:
    JSON_PATH.write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    fieldnames = [
        "shift_id",
        "shift_name",
        "scenario_id",
        "run_number",
        "mode",
        "completed_state",
        "elapsed_ms",
        "planned_ids",
        "assignments",
        "urgent_count",
        "total_mass_kg",
        "total_time_min",
        "reference_urgent_count",
        "reference_total_mass_kg",
        "reference_total_time_min",
        "reference_elapsed_ms",
        "matches_reference_urgent",
        "matches_reference_mass",
        "matches_reference_time",
        "matches_reference_plan",
        "limits_ok",
        "unique_point_ids",
    ]
    with CSV_PATH.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    **row,
                    "completed_state": json.dumps(
                        row["completed_state"], ensure_ascii=False
                    ),
                    "planned_ids": json.dumps(
                        row["planned_ids"], ensure_ascii=False
                    ),
                    "assignments": json.dumps(
                        row["assignments"], ensure_ascii=False
                    ),
                }
            )


def _summary(rows: list[dict[str, Any]]) -> None:
    print("Сверка с независимым эталоном (совпадений из 12 сценариев):")
    for mode in MODES:
        mode_rows = [row for row in rows if row["mode"] == mode]
        print(
            f"  Режим {mode}: срочные "
            f"{sum(row['matches_reference_urgent'] for row in mode_rows)}/12, "
            f"масса {sum(row['matches_reference_mass'] for row in mode_rows)}/12, "
            f"время {sum(row['matches_reference_time'] for row in mode_rows)}/12"
        )

    losses = []
    for shift_id in sorted({row["shift_id"] for row in rows}):
        for scenario_id in dict.fromkeys(
            row["scenario_id"] for row in rows if row["shift_id"] == shift_id
        ):
            by_mode = {
                row["mode"]: row
                for row in rows
                if row["shift_id"] == shift_id
                and row["scenario_id"] == scenario_id
            }
            if by_mode["B"]["urgent_count"] < by_mode["C"]["urgent_count"]:
                losses.append((shift_id, scenario_id, by_mode["B"], by_mode["C"]))

    print("Разбор смены, где B уступил C по срочным точкам:")
    if not losses:
        print("  В этих данных режим B не уступил C по срочным точкам.")
        return
    for shift_id in sorted({item[0] for item in losses}):
        print(f"  Смена {shift_id}:")
        for loss_shift, scenario_id, mode_b, mode_c in losses:
            if loss_shift != shift_id:
                continue
            print(
                f"    {scenario_id}: B={mode_b['urgent_count']} срочных, "
                f"{mode_b['total_mass_kg']} кг, {mode_b['total_time_min']} мин; "
                f"C={mode_c['urgent_count']} срочных, "
                f"{mode_c['total_mass_kg']} кг, {mode_c['total_time_min']} мин."
            )
            print(f"      B: {mode_b['assignments']}")
            print(f"      C: {mode_c['assignments']}")
            print(
                "      Причина: B сначала фиксирует лучший одиночный рейс T2; "
                "в mass_bound он занимает A и B в T2, после чего срочная C "
                "не помещается в T1 по времени. Совместный C отправляет A в T1, "
                "а B и C — в T2."
            )


def main() -> None:
    shifts_data = json.loads(SHIFTS_PATH.read_text(encoding="utf-8"))
    shifts = shifts_data["shifts"]
    if len(shifts) != 4:
        raise ValueError(f"Ожидалось 4 смены, получено {len(shifts)}.")

    rows: list[dict[str, Any]] = []
    for shift in shifts:
        if not 5 <= len(shift["points"]) <= 8:
            raise ValueError(
                f"Смена {shift['id']}: число точек должно быть от 5 до 8."
            )
        initial_state = {
            truck["id"]: list(truck["completed_ids"]) for truck in shift["trucks"]
        }
        baseline_rows, _, baseline_trucks, baseline_points = _run_scenario(
            shift, "baseline", 1, initial_state, False
        )
        rows.extend(baseline_rows)
        c_plan = next(row for row in baseline_rows if row["mode"] == "C")
        first_planned_id = next(
            (
                point_id
                for truck in baseline_trucks
                for point_id in c_plan["planned_ids"][truck.id]
            ),
            None,
        )
        fixed_id = shift["first_completed_id"]
        if first_planned_id != fixed_id:
            raise ValueError(
                f"Смена {shift['id']}: first_completed_id={fixed_id!r}, "
                f"но первым в плане C является {first_planned_id!r}."
            )
        owner = next(
            truck_id
            for truck_id, ids in c_plan["planned_ids"].items()
            if fixed_id in ids
        )
        if not any(point.id == fixed_id for point in baseline_points):
            raise ValueError(
                f"Смена {shift['id']}: first_completed_id={fixed_id!r} "
                "отсутствует среди точек."
            )

        reduced_rows, _, _, _ = _run_scenario(
            shift, "t2_time_minus_5", 2, initial_state, True
        )
        rows.extend(reduced_rows)
        completed_state = deepcopy(initial_state)
        completed_state[owner].append(fixed_id)
        completed_rows, _, _, _ = _run_scenario(
            shift,
            "first_c_trip_completed_plus_t2_time_minus_5",
            3,
            completed_state,
            True,
        )
        rows.extend(completed_rows)

    if len(rows) != 36:
        raise AssertionError(f"Ожидалось 36 результатов, получено {len(rows)}.")
    _write_results(rows)
    _summary(rows)
    print(f"Сохранено строк результатов: {len(rows)}")
    print(f"CSV: {CSV_PATH}")
    print(f"JSON: {JSON_PATH}")


if __name__ == "__main__":
    main()