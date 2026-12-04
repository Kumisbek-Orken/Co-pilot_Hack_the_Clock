from __future__ import annotations

import csv
import json
import sys
import time
from itertools import product
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.models import PlanRequest
from backend.solver import solve_plan


SHIFTS_PATH = ROOT / "data" / "experiment_shifts.json"
RESULTS_JSON_PATH = ROOT / "data" / "experiment_results.json"
RESULTS_CSV_PATH = ROOT / "data" / "experiment_results.csv"
MODES = ("mode_A", "mode_B", "mode_C")
SCENARIOS = (
    ("run_1", "Исходная смена"),
    ("run_2", "Снижение времени T2 на 5 минут"),
    ("run_3", "Выполнена первая точка плана C + снижение времени T2 на 5 минут"),
)


def _urgent(point: dict[str, Any]) -> bool:
    return point["fill_pct"] >= 85


def _totals(ids: set[str], points_by_id: dict[str, dict[str, Any]]) -> tuple[float, float]:
    return (
        sum(points_by_id[point_id]["mass_kg"] for point_id in ids),
        sum(points_by_id[point_id]["time_min"] for point_id in ids),
    )


def _fixed_state(
    trucks: list[dict[str, Any]], completed: dict[str, list[str]]
) -> list[dict[str, Any]]:
    return [
        {**truck, "completed_ids": list(completed[truck["id"]])}
        for truck in trucks
    ]


def _choose_subset(
    points: list[dict[str, Any]],
    truck: dict[str, Any],
    points_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    fixed_ids = set(truck["completed_ids"])
    fixed_mass, fixed_time = _totals(fixed_ids, points_by_id)
    if fixed_mass > truck["max_mass_kg"] or fixed_time > truck["max_time_min"]:
        return []

    best_key: tuple[Any, ...] | None = None
    best_ids: list[str] = []
    for choices in product((False, True), repeat=len(points)):
        selected = [
            point["id"] for point, include in zip(points, choices) if include
        ]
        all_ids = fixed_ids | set(selected)
        mass, elapsed = _totals(all_ids, points_by_id)
        if mass > truck["max_mass_kg"] or elapsed > truck["max_time_min"]:
            continue
        key = (
            -sum(_urgent(points_by_id[point_id]) for point_id in all_ids),
            -mass,
            elapsed,
            tuple(sorted(all_ids)),
        )
        if best_key is None or key < best_key:
            best_key = key
            best_ids = selected
    return sorted(best_ids)


def _make_assignment(
    request: dict[str, Any], assigned: list[list[str]]
) -> dict[str, Any]:
    points_by_id = {point["id"]: point for point in request["points"]}
    trucks_result = []
    for truck, planned_ids in zip(request["trucks"], assigned):
        fixed_ids = set(truck["completed_ids"])
        all_ids = fixed_ids | set(planned_ids)
        mass, elapsed = _totals(all_ids, points_by_id)
        trucks_result.append(
            {
                "id": truck["id"],
                "completed_ids": sorted(fixed_ids),
                "planned_ids": sorted(planned_ids),
                "all_ids": sorted(all_ids),
                "used_mass_kg": mass,
                "used_time_min": elapsed,
                "limit_exceeded": (
                    mass > truck["max_mass_kg"]
                    or elapsed > truck["max_time_min"]
                ),
            }
        )
    planned_ids = {
        point_id for truck in trucks_result for point_id in truck["all_ids"]
    }
    return {
        "trucks": trucks_result,
        "deferred_ids": sorted(set(points_by_id) - planned_ids),
        "urgent_count": sum(
            _urgent(points_by_id[point_id])
            for point_id in planned_ids
        ),
        "total_mass_kg": sum(truck["used_mass_kg"] for truck in trucks_result),
        "total_time_min": sum(truck["used_time_min"] for truck in trucks_result),
    }


def _mode_a(request: dict[str, Any]) -> dict[str, Any]:
    points_by_id = {point["id"]: point for point in request["points"]}
    trucks = request["trucks"]
    assigned = [set() for _ in trucks]
    all_fixed = set().union(*(set(truck["completed_ids"]) for truck in trucks))
    used = [
        _totals(set(truck["completed_ids"]), points_by_id)
        for truck in trucks
    ]
    for point in sorted(request["points"], key=lambda item: item["id"]):
        if point["id"] in all_fixed:
            continue
        for index, truck in enumerate(trucks):
            mass, elapsed = used[index]
            if (
                mass + point["mass_kg"] <= truck["max_mass_kg"]
                and elapsed + point["time_min"] <= truck["max_time_min"]
            ):
                assigned[index].add(point["id"])
                used[index] = (
                    mass + point["mass_kg"],
                    elapsed + point["time_min"],
                )
                break
    return _make_assignment(request, [sorted(ids) for ids in assigned])


def _mode_b(request: dict[str, Any]) -> dict[str, Any]:
    points_by_id = {point["id"]: point for point in request["points"]}
    trucks = request["trucks"]
    fixed_ids = set().union(*(set(truck["completed_ids"]) for truck in trucks))
    free_points = [
        point for point in request["points"] if point["id"] not in fixed_ids
    ]
    second_route = _choose_subset(free_points, trucks[1], points_by_id)
    second_ids = set(trucks[1]["completed_ids"]) | set(second_route)
    first_candidates = [
        point for point in free_points if point["id"] not in second_ids
    ]
    first_route = _choose_subset(first_candidates, trucks[0], points_by_id)
    return _make_assignment(request, [first_route, second_route])


def _mode_c(request: dict[str, Any]) -> dict[str, Any]:
    result = solve_plan(PlanRequest(mode="dual", **request))
    return {
        "trucks": [
            {
                "id": truck.id,
                "completed_ids": truck.completed_ids,
                "planned_ids": truck.planned_ids,
                "all_ids": truck.all_ids,
                "used_mass_kg": truck.used_mass_kg,
                "used_time_min": truck.used_time_min,
                "limit_exceeded": truck.limit_exceeded,
            }
            for truck in result.trucks
        ],
        "deferred_ids": sorted(point.id for point in result.deferred),
        "urgent_count": result.summary.urgent_count,
        "total_mass_kg": result.summary.total_mass_kg,
        "total_time_min": result.summary.total_time_min,
    }


def _oracle(request: dict[str, Any]) -> dict[str, Any]:
    points_by_id = {point["id"]: point for point in request["points"]}
    trucks = request["trucks"]
    fixed_ids = [set(truck["completed_ids"]) for truck in trucks]
    fixed_union = set().union(*fixed_ids)
    free_points = [
        point for point in request["points"] if point["id"] not in fixed_union
    ]
    best_key: tuple[Any, ...] | None = None
    best_assignment: list[list[str]] = [[], []]
    for choices in product((0, 1, 2), repeat=len(free_points)):
        assigned = [[], []]
        for point, choice in zip(free_points, choices):
            if choice:
                assigned[choice - 1].append(point["id"])

        route_ids = [
            fixed_ids[index] | set(assigned[index])
            for index in range(2)
        ]
        totals = [_totals(ids, points_by_id) for ids in route_ids]
        if any(
            totals[index][0] > trucks[index]["max_mass_kg"]
            or totals[index][1] > trucks[index]["max_time_min"]
            for index in range(2)
        ):
            continue
        planned_union = set().union(*route_ids)
        urgent_count = sum(_urgent(points_by_id[id_]) for id_ in planned_union)
        total_mass = sum(mass for mass, _ in totals)
        total_time = sum(elapsed for _, elapsed in totals)
        lexical = tuple(tuple(sorted(ids)) for ids in route_ids)
        key = (-urgent_count, -total_mass, total_time, lexical)
        if best_key is None or key < best_key:
            best_key = key
            best_assignment = assigned
    return _make_assignment(request, [sorted(ids) for ids in best_assignment])


def _validate(
    result: dict[str, Any], request: dict[str, Any]
) -> list[str]:
    violations = []
    assigned_ids = [
        point_id
        for truck in result["trucks"]
        for point_id in truck["all_ids"]
    ]
    if len(assigned_ids) != len(set(assigned_ids)):
        violations.append("Точка назначена более чем одной машине.")
    all_reported = assigned_ids + result["deferred_ids"]
    if len(all_reported) != len(set(all_reported)):
        violations.append("Дубликат точки между назначенными и отложенными.")
    expected_ids = {point["id"] for point in request["points"]}
    if set(assigned_ids) | set(result["deferred_ids"]) != expected_ids:
        violations.append("Потеряна или добавлена точка.")
    for truck, truck_result in zip(request["trucks"], result["trucks"]):
        if truck_result["limit_exceeded"]:
            violations.append(f"Нарушен лимит {truck['id']}.")
    return violations


def _scenario_requests(
    shift: dict[str, Any],
) -> list[tuple[str, str, dict[str, Any]]]:
    base_trucks = shift["trucks"]
    base_completed = {
        truck["id"]: list(truck["completed_ids"]) for truck in base_trucks
    }
    first = {
        "points": shift["points"],
        "trucks": _fixed_state(base_trucks, base_completed),
    }
    reduced_trucks = [
        {
            **truck,
            "max_time_min": (
                max(0, truck["max_time_min"] - 5)
                if truck["id"] == "T2"
                else truck["max_time_min"]
            ),
        }
        for truck in base_trucks
    ]
    second = {
        "points": shift["points"],
        "trucks": _fixed_state(reduced_trucks, base_completed),
    }
    first_c_plan = _mode_c(first)
    first_trip = shift["first_completed_trip_id"]
    planned_owner = next(
        (
            truck["id"]
            for truck in first_c_plan["trucks"]
            if first_trip in truck["planned_ids"]
        ),
        None,
    )
    if planned_owner is None:
        raise ValueError(
            f"{shift['id']}: first_completed_trip_id {first_trip!r} "
            "must be assigned as a planned point by mode_C in run_1."
        )
    third_completed = {key: list(ids) for key, ids in base_completed.items()}
    third_completed[planned_owner].append(first_trip)
    third = {
        "points": shift["points"],
        "trucks": _fixed_state(reduced_trucks, third_completed),
    }
    return [
        (scenario_id, label, request)
        for (scenario_id, label), request in zip(SCENARIOS, (first, second, third))
    ]


def _run_experiments(shifts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    runners = {"mode_A": _mode_a, "mode_B": _mode_b, "mode_C": _mode_c}
    for shift in shifts:
        for scenario_id, scenario_name, request in _scenario_requests(shift):
            reference = _oracle(request)
            for mode in MODES:
                started = time.perf_counter_ns()
                result = runners[mode](request)
                elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
                violations = _validate(result, request)
                rows.append(
                    {
                        "shift_id": shift["id"],
                        "shift_name": shift["name"],
                        "scenario_id": scenario_id,
                        "scenario_name": scenario_name,
                        "mode": mode,
                        "elapsed_ms": round(elapsed_ms, 6),
                        "urgent_count": result["urgent_count"],
                        "total_mass_kg": result["total_mass_kg"],
                        "total_time_min": result["total_time_min"],
                        "assigned_ids_by_truck": {
                            truck["id"]: truck["all_ids"]
                            for truck in result["trucks"]
                        },
                        "planned_ids_by_truck": {
                            truck["id"]: truck["planned_ids"]
                            for truck in result["trucks"]
                        },
                        "completed_ids_by_truck": {
                            truck["id"]: truck["completed_ids"]
                            for truck in result["trucks"]
                        },
                        "truck_usage_by_truck": {
                            truck["id"]: {
                                "max_mass_kg": request["trucks"][index]["max_mass_kg"],
                                "max_time_min": request["trucks"][index]["max_time_min"],
                                "used_mass_kg": truck["used_mass_kg"],
                                "used_time_min": truck["used_time_min"],
                                "limit_exceeded": truck["limit_exceeded"],
                            }
                            for index, truck in enumerate(result["trucks"])
                        },
                        "deferred_ids": result["deferred_ids"],
                        "reference_urgent_count": reference["urgent_count"],
                        "reference_total_mass_kg": reference["total_mass_kg"],
                        "reference_total_time_min": reference["total_time_min"],
                        "matches_reference_urgent": (
                            result["urgent_count"] == reference["urgent_count"]
                        ),
                        "matches_reference_mass": (
                            result["total_mass_kg"] == reference["total_mass_kg"]
                        ),
                        "matches_reference_time": (
                            result["total_time_min"] == reference["total_time_min"]
                        ),
                        "valid": not violations,
                        "violations": violations,
                    }
                )
    return rows


def _write_results(rows: list[dict[str, Any]]) -> None:
    summary = {
        mode: {
            metric: sum(row[f"matches_reference_{metric}"] for row in rows if row["mode"] == mode)
            for metric in ("urgent", "mass", "time")
        }
        for mode in MODES
    }
    RESULTS_JSON_PATH.write_text(
        json.dumps(
            {"summary": summary, "results": rows},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    fieldnames = list(rows[0])
    with RESULTS_CSV_PATH.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: json.dumps(value, ensure_ascii=False)
                    if isinstance(value, (dict, list))
                    else value
                    for key, value in row.items()
                }
            )


def _print_summary(rows: list[dict[str, Any]]) -> None:
    print("Сводка совпадений с независимым эталоном (из 12 сценариев):")
    for mode in MODES:
        mode_rows = [row for row in rows if row["mode"] == mode]
        print(
            f"  {mode}: срочные точки "
            f"{sum(row['matches_reference_urgent'] for row in mode_rows)}/12, "
            f"масса {sum(row['matches_reference_mass'] for row in mode_rows)}/12, "
            f"время {sum(row['matches_reference_time'] for row in mode_rows)}/12"
        )

    print("\nСмены, где B уступил C по срочным точкам:")
    comparisons = []
    for shift_id in dict.fromkeys(row["shift_id"] for row in rows):
        for scenario_id in dict.fromkeys(
            row["scenario_id"] for row in rows if row["shift_id"] == shift_id
        ):
            b = next(
                row for row in rows
                if row["shift_id"] == shift_id
                and row["scenario_id"] == scenario_id
                and row["mode"] == "mode_B"
            )
            c = next(
                row for row in rows
                if row["shift_id"] == shift_id
                and row["scenario_id"] == scenario_id
                and row["mode"] == "mode_C"
            )
            if b["urgent_count"] < c["urgent_count"]:
                comparisons.append((b, c))
    if not comparisons:
        print("  Нет таких прогонов.")
    for b, c in comparisons:
        print(
            f"  {b['shift_id']} / {b['scenario_id']}: "
            f"B={b['urgent_count']} срочных, {b['assigned_ids_by_truck']}; "
            f"C={c['urgent_count']} срочных, {c['assigned_ids_by_truck']}. "
            f"Эталон: {b['reference_urgent_count']} срочных, "
            f"{b['reference_total_mass_kg']} кг, "
            f"{b['reference_total_time_min']} мин."
        )

    invalid_rows = [row for row in rows if not row["valid"]]
    if invalid_rows:
        details = "; ".join(
            f"{row['shift_id']}/{row['scenario_id']}/{row['mode']}: "
            f"{', '.join(row['violations'])}"
            for row in invalid_rows
        )
        raise RuntimeError(f"Обнаружены нарушения лимитов/дубликаты: {details}")


def main() -> None:
    shifts = json.loads(SHIFTS_PATH.read_text(encoding="utf-8"))
    if len(shifts) != 4:
        raise ValueError(f"Ожидалось 4 смены, получено {len(shifts)}.")
    for shift in shifts:
        if not 5 <= len(shift["points"]) <= 8:
            raise ValueError(f"{shift['id']}: число точек должно быть от 5 до 8.")
        if [truck["id"] for truck in shift["trucks"]] != ["T1", "T2"]:
            raise ValueError(f"{shift['id']}: ожидаются машины T1 и T2.")
    rows = _run_experiments(shifts)
    if len(rows) != 36:
        raise RuntimeError(f"Ожидалось 36 результатов, получено {len(rows)}.")
    _write_results(rows)
    _print_summary(rows)
    print(f"\nРезультаты записаны: {RESULTS_CSV_PATH} и {RESULTS_JSON_PATH}")


if __name__ == "__main__":
    main()