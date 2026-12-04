from __future__ import annotations

import csv
import json
import math
import time
from itertools import product
from pathlib import Path
from typing import Any, Callable

from backend.models import PlanRequest
from backend.solver import solve_plan


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SHIFTS_PATH = DATA_DIR / "experiment_shifts.json"
DEFAULT_SHIFT_PATH = DATA_DIR / "default_shift.json"
CSV_PATH = DATA_DIR / "experiment_results.csv"
JSON_PATH = DATA_DIR / "experiment_results.json"
MODE_NAMES = ("mode_A", "mode_B", "mode_C")
SCENARIOS = (
    ("run_1", "Исходная смена"),
    ("run_2", "Лимит времени T2 снижен на 5 минут"),
    ("run_3", "Первая точка плана C выполнена; лимит T2 снижен на 5 минут"),
)

Plan = dict[str, Any]
Runner = Callable[[dict[str, Any]], Plan]


def _is_urgent(point: dict[str, Any]) -> bool:
    return point["fill_pct"] >= 85


def _used(
    ids: set[str], points_by_id: dict[str, dict[str, Any]]
) -> tuple[float, float]:
    return (
        sum(points_by_id[point_id]["mass_kg"] for point_id in ids),
        sum(points_by_id[point_id]["time_min"] for point_id in ids),
    )


def _assemble_plan(
    request: dict[str, Any], planned_by_truck: list[list[str]]
) -> Plan:
    points_by_id = {point["id"]: point for point in request["points"]}
    truck_results = []
    for truck, planned_ids in zip(request["trucks"], planned_by_truck):
        completed_ids = set(truck["completed_ids"])
        all_ids = completed_ids | set(planned_ids)
        used_mass, used_time = _used(all_ids, points_by_id)
        truck_results.append(
            {
                "id": truck["id"],
                "completed_ids": sorted(completed_ids),
                "planned_ids": sorted(planned_ids),
                "all_ids": sorted(all_ids),
                "used_mass_kg": used_mass,
                "used_time_min": used_time,
                "limit_exceeded": (
                    used_mass > truck["max_mass_kg"]
                    or used_time > truck["max_time_min"]
                ),
            }
        )

    assigned = {
        point_id for truck in truck_results for point_id in truck["all_ids"]
    }
    return {
        "trucks": truck_results,
        "deferred_ids": sorted(set(points_by_id) - assigned),
        "urgent_count": sum(
            _is_urgent(points_by_id[point_id]) for point_id in assigned
        ),
        "total_mass_kg": sum(
            truck["used_mass_kg"] for truck in truck_results
        ),
        "total_time_min": sum(
            truck["used_time_min"] for truck in truck_results
        ),
    }


def _mode_a(request: dict[str, Any]) -> Plan:
    points_by_id = {point["id"]: point for point in request["points"]}
    trucks = request["trucks"]
    fixed_ids = set().union(*(set(truck["completed_ids"]) for truck in trucks))
    planned: list[list[str]] = [[] for _ in trucks]
    used = [
        _used(set(truck["completed_ids"]), points_by_id) for truck in trucks
    ]

    for point in sorted(request["points"], key=lambda item: item["id"]):
        if point["id"] in fixed_ids:
            continue
        for index, truck in enumerate(trucks):
            mass, elapsed = used[index]
            if (
                mass + point["mass_kg"] <= truck["max_mass_kg"]
                and elapsed + point["time_min"] <= truck["max_time_min"]
            ):
                planned[index].append(point["id"])
                used[index] = (
                    mass + point["mass_kg"],
                    elapsed + point["time_min"],
                )
                break

    return _assemble_plan(request, planned)


def _best_single_truck_subset(
    candidates: list[dict[str, Any]],
    truck: dict[str, Any],
    points_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    completed = set(truck["completed_ids"])
    spent_mass, spent_time = _used(completed, points_by_id)
    if spent_mass > truck["max_mass_kg"] or spent_time > truck["max_time_min"]:
        return []

    best_key: tuple[Any, ...] | None = None
    best_ids: list[str] = []
    for choices in product((False, True), repeat=len(candidates)):
        selected = [
            point["id"]
            for point, include in zip(candidates, choices)
            if include
        ]
        all_ids = completed | set(selected)
        mass, elapsed = _used(all_ids, points_by_id)
        if mass > truck["max_mass_kg"] or elapsed > truck["max_time_min"]:
            continue

        key = (
            -sum(_is_urgent(points_by_id[point_id]) for point_id in all_ids),
            -mass,
            elapsed,
            tuple(sorted(all_ids)),
        )
        if best_key is None or key < best_key:
            best_key = key
            best_ids = selected
    return sorted(best_ids)


def _single_truck_plan(
    points: list[dict[str, Any]], max_mass_kg: float, max_time_min: float
) -> dict[str, Any]:
    truck = {
        "id": "T1",
        "name": "Машина 1",
        "max_mass_kg": max_mass_kg,
        "max_time_min": max_time_min,
        "completed_ids": [],
    }
    request = {"points": points, "trucks": [truck]}
    points_by_id = {point["id"]: point for point in points}

    greedy_ids = []
    used_mass = 0.0
    used_time = 0.0
    for point in sorted(points, key=lambda item: item["id"]):
        if (
            used_mass + point["mass_kg"] <= max_mass_kg
            and used_time + point["time_min"] <= max_time_min
        ):
            greedy_ids.append(point["id"])
            used_mass += point["mass_kg"]
            used_time += point["time_min"]

    optimal_ids = _best_single_truck_subset(points, truck, points_by_id)
    baseline = _assemble_plan(request, [greedy_ids])
    optimal = _assemble_plan(request, [optimal_ids])

    def report(plan: Plan) -> dict[str, Any]:
        return {
            "planned_ids": plan["trucks"][0]["planned_ids"],
            "urgent_count": plan["urgent_count"],
            "total_mass_kg": plan["total_mass_kg"],
            "total_time_min": plan["total_time_min"],
            "deferred_ids": plan["deferred_ids"],
        }

    return {
        "limits": {"max_mass_kg": max_mass_kg, "max_time_min": max_time_min},
        "baseline_id_order": report(baseline),
        "optimal_subset": report(optimal),
        "same_plan": (
            baseline["trucks"][0]["planned_ids"]
            == optimal["trucks"][0]["planned_ids"]
        ),
    }


def _single_truck_comparison() -> dict[str, Any]:
    points = json.loads(DEFAULT_SHIFT_PATH.read_text(encoding="utf-8"))
    cases = [
        {
            "id": "greedy_loses_urgent",
            "name": "Лимиты 45 кг / 35 мин",
            **_single_truck_plan(points, 45, 35),
        },
        {
            "id": "same_plan",
            "name": "Одинаковый результат при лимитах 50 кг / 35 мин",
            **_single_truck_plan(points, 50, 35),
        },
    ]
    expected = (
        (["A", "D"], ["B", "C"], 1, 2),
        (["A", "B"], ["A", "B"], 2, 2),
    )
    for case, (baseline_ids, optimal_ids, baseline_urgent, optimal_urgent) in zip(
        cases, expected
    ):
        baseline = case["baseline_id_order"]
        optimal = case["optimal_subset"]
        if (
            baseline["planned_ids"] != baseline_ids
            or optimal["planned_ids"] != optimal_ids
            or baseline["urgent_count"] != baseline_urgent
            or optimal["urgent_count"] != optimal_urgent
            or (case["id"] == "same_plan") != case["same_plan"]
        ):
            raise RuntimeError(
                f"Контроль однорейсового сравнения не пройден: {case['id']}."
            )
    return {
        "description": (
            "Базовый алгоритм проходит точки по ID; оптимальный перебирает "
            "подмножества по срочности, массе, времени и ID."
        ),
        "cases": cases,
    }


def _mode_b(request: dict[str, Any]) -> Plan:
    points_by_id = {point["id"]: point for point in request["points"]}
    trucks = request["trucks"]
    fixed_ids = set().union(*(set(truck["completed_ids"]) for truck in trucks))
    free_points = [
        point for point in request["points"] if point["id"] not in fixed_ids
    ]

    # This intentionally optimizes T2 first, then gives T1 only the remainder.
    t2_plan = _best_single_truck_subset(
        free_points, trucks[1], points_by_id
    )
    t2_all_ids = set(trucks[1]["completed_ids"]) | set(t2_plan)
    t1_candidates = [
        point for point in free_points if point["id"] not in t2_all_ids
    ]
    t1_plan = _best_single_truck_subset(
        t1_candidates, trucks[0], points_by_id
    )
    return _assemble_plan(request, [t1_plan, t2_plan])


def _mode_c(request: dict[str, Any]) -> Plan:
    response = solve_plan(PlanRequest(mode="dual", **request))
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
            for truck in response.trucks
        ],
        "deferred_ids": sorted(point.id for point in response.deferred),
        "urgent_count": response.summary.urgent_count,
        "total_mass_kg": response.summary.total_mass_kg,
        "total_time_min": response.summary.total_time_min,
    }


def _reference_plan(request: dict[str, Any]) -> Plan:
    """Independent exhaustive 3^N oracle for the two-truck optimum."""
    points_by_id = {point["id"]: point for point in request["points"]}
    trucks = request["trucks"]
    completed = [set(truck["completed_ids"]) for truck in trucks]
    completed_union = set().union(*completed)
    free_points = [
        point for point in request["points"] if point["id"] not in completed_union
    ]
    best_key: tuple[Any, ...] | None = None
    best_assignment: list[list[str]] = [[], []]

    for choices in product((0, 1, 2), repeat=len(free_points)):
        assigned: list[list[str]] = [[], []]
        for point, destination in zip(free_points, choices):
            if destination:
                assigned[destination - 1].append(point["id"])

        route_ids = [
            completed[index] | set(assigned[index]) for index in range(2)
        ]
        route_totals = [
            _used(ids, points_by_id) for ids in route_ids
        ]
        if any(
            route_totals[index][0] > trucks[index]["max_mass_kg"]
            or route_totals[index][1] > trucks[index]["max_time_min"]
            for index in range(2)
        ):
            continue

        all_ids = set().union(*route_ids)
        urgent_count = sum(_is_urgent(points_by_id[id_]) for id_ in all_ids)
        total_mass = sum(mass for mass, _ in route_totals)
        total_time = sum(elapsed for _, elapsed in route_totals)
        key = (
            -urgent_count,
            -total_mass,
            total_time,
            tuple(tuple(sorted(ids)) for ids in route_ids),
        )
        if best_key is None or key < best_key:
            best_key = key
            best_assignment = assigned

    return _assemble_plan(request, best_assignment)


def _validate_plan(plan: Plan, request: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    all_ids = [point_id for truck in plan["trucks"] for point_id in truck["all_ids"]]
    reported_ids = all_ids + plan["deferred_ids"]
    expected_ids = {point["id"] for point in request["points"]}

    if len(all_ids) != len(set(all_ids)):
        issues.append("Точка назначена более чем одной машине.")
    if len(reported_ids) != len(set(reported_ids)):
        issues.append("Есть дубликаты между выполненными и отложенными точками.")
    if set(reported_ids) != expected_ids:
        issues.append("Результат теряет или добавляет точки.")

    for truck, output in zip(request["trucks"], plan["trucks"]):
        if output["limit_exceeded"]:
            issues.append(f"Нарушен лимит {truck['id']}.")
        if not set(truck["completed_ids"]).issubset(output["all_ids"]):
            issues.append(f"Потеряны выполненные точки {truck['id']}.")
    return issues


def _first_planned_id(plan: Plan) -> tuple[str, str] | None:
    for truck in plan["trucks"]:
        if truck["planned_ids"]:
            return truck["id"], sorted(truck["planned_ids"])[0]
    return None


def _build_scenarios(
    shift: dict[str, Any],
) -> list[tuple[str, str, dict[str, Any]]]:
    base_trucks = shift["trucks"]
    baseline = {
        truck["id"]: list(truck["completed_ids"]) for truck in base_trucks
    }
    run_1 = {
        "points": shift["points"],
        "trucks": [
            {**truck, "completed_ids": baseline[truck["id"]]}
            for truck in base_trucks
        ],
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
    run_2 = {
        "points": shift["points"],
        "trucks": [
            {**truck, "completed_ids": baseline[truck["id"]]}
            for truck in reduced_trucks
        ],
    }

    first_plan = _mode_c(run_1)
    first_trip = _first_planned_id(first_plan)
    configured_trip_id = shift["first_completed_trip_id"]
    if first_trip is None or first_trip[1] != configured_trip_id:
        actual = None if first_trip is None else first_trip[1]
        raise ValueError(
            f"{shift['id']}: first_completed_trip_id "
            f"{configured_trip_id!r} does not match the first planned C trip "
            f"{actual!r}."
        )
    third_completed = {key: list(ids) for key, ids in baseline.items()}
    third_completed[first_trip[0]].append(first_trip[1])
    run_3 = {
        "points": shift["points"],
        "trucks": [
            {**truck, "completed_ids": third_completed[truck["id"]]}
            for truck in reduced_trucks
        ],
    }

    return [
        (scenario_id, label, request)
        for (scenario_id, label), request in zip(
            SCENARIOS, (run_1, run_2, run_3)
        )
    ]


def _close(left: float, right: float) -> bool:
    return math.isclose(left, right, rel_tol=0.0, abs_tol=1e-9)


def _run(
    shifts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    runners: dict[str, Runner] = {
        "mode_A": _mode_a,
        "mode_B": _mode_b,
        "mode_C": _mode_c,
    }
    records = []

    for shift in shifts:
        for scenario_id, scenario_name, request in _build_scenarios(shift):
            reference = _reference_plan(request)
            for mode in MODE_NAMES:
                started = time.perf_counter_ns()
                plan = runners[mode](request)
                elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
                issues = _validate_plan(plan, request)
                records.append(
                    {
                        "shift_id": shift["id"],
                        "shift_name": shift["name"],
                        "scenario_id": scenario_id,
                        "scenario_name": scenario_name,
                        "mode": mode,
                        "elapsed_ms": round(elapsed_ms, 6),
                        "urgent_count": plan["urgent_count"],
                        "total_mass_kg": plan["total_mass_kg"],
                        "total_time_min": plan["total_time_min"],
                        "assigned_ids_by_truck": {
                            truck["id"]: truck["all_ids"]
                            for truck in plan["trucks"]
                        },
                        "planned_ids_by_truck": {
                            truck["id"]: truck["planned_ids"]
                            for truck in plan["trucks"]
                        },
                        "completed_ids_by_truck": {
                            truck["id"]: truck["completed_ids"]
                            for truck in plan["trucks"]
                        },
                        "truck_usage_by_truck": {
                            truck["id"]: {
                                "max_mass_kg": request["trucks"][index]["max_mass_kg"],
                                "max_time_min": request["trucks"][index]["max_time_min"],
                                "used_mass_kg": truck["used_mass_kg"],
                                "used_time_min": truck["used_time_min"],
                                "limit_exceeded": truck["limit_exceeded"],
                            }
                            for index, truck in enumerate(plan["trucks"])
                        },
                        "deferred_ids": plan["deferred_ids"],
                        "reference_urgent_count": reference["urgent_count"],
                        "reference_total_mass_kg": reference["total_mass_kg"],
                        "reference_total_time_min": reference["total_time_min"],
                        "matches_reference_urgent": (
                            plan["urgent_count"] == reference["urgent_count"]
                        ),
                        "matches_reference_mass": _close(
                            plan["total_mass_kg"], reference["total_mass_kg"]
                        ),
                        "matches_reference_time": _close(
                            plan["total_time_min"], reference["total_time_min"]
                        ),
                        "valid": not issues,
                        "validation_issues": issues,
                    }
                )

    return records


def _write_results(
    records: list[dict[str, Any]],
    single_truck_comparison: dict[str, Any],
) -> None:
    summary = {
        mode: {
            metric: sum(
                record[f"matches_reference_{metric}"]
                for record in records
                if record["mode"] == mode
            )
            for metric in ("urgent", "mass", "time")
        }
        for mode in MODE_NAMES
    }
    JSON_PATH.write_text(
        json.dumps(
            {
                "summary": summary,
                "results": records,
                "single_truck_comparison": single_truck_comparison,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    fields = list(records[0])
    with CSV_PATH.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for record in records:
            writer.writerow(
                {
                    key: (
                        json.dumps(value, ensure_ascii=False)
                        if isinstance(value, (dict, list))
                        else value
                    )
                    for key, value in record.items()
                }
            )


def _print_summary(
    records: list[dict[str, Any]],
    single_truck_comparison: dict[str, Any],
) -> None:
    print("Сводка совпадений с эталоном (из 12 сценариев)")
    print(f"{'Режим':<10} {'Срочные точки':>15} {'Масса':>10} {'Время':>10}")
    for mode in MODE_NAMES:
        subset = [record for record in records if record["mode"] == mode]
        counts = [
            sum(record[f"matches_reference_{metric}"] for record in subset)
            for metric in ("urgent", "mass", "time")
        ]
        print(f"{mode:<10} {counts[0]:>11}/12 {counts[1]:>8}/12 {counts[2]:>8}/12")

    invalid = [record for record in records if not record["valid"]]
    if invalid:
        details = "; ".join(
            f"{record['shift_id']}/{record['scenario_id']}/{record['mode']}: "
            f"{', '.join(record['validation_issues'])}"
            for record in invalid
        )
        raise RuntimeError(f"Нарушения лимитов или дубликаты точек: {details}")

    b_lost = []
    for record in records:
        if record["mode"] != "mode_B":
            continue
        c_record = next(
            other
            for other in records
            if other["shift_id"] == record["shift_id"]
            and other["scenario_id"] == record["scenario_id"]
            and other["mode"] == "mode_C"
        )
        if record["urgent_count"] < c_record["urgent_count"]:
            b_lost.append((record, c_record))
    print("\nСценарии, где B уступил C по срочным точкам:")
    if not b_lost:
        print("  Нет.")
    for mode_b, mode_c in b_lost:
        print(
            f"  {mode_b['shift_id']} / {mode_b['scenario_id']}: "
            f"B={mode_b['urgent_count']} ({mode_b['assigned_ids_by_truck']}), "
            f"C={mode_c['urgent_count']} ({mode_c['assigned_ids_by_truck']})."
        )

    print("\nСравнение одного рейса (A–D):")
    for case in single_truck_comparison["cases"]:
        baseline = case["baseline_id_order"]
        optimal = case["optimal_subset"]
        print(
            f"  {case['name']}: по ID "
            f"{','.join(baseline['planned_ids'])} "
            f"({baseline['urgent_count']} ср., {baseline['total_mass_kg']} кг, "
            f"{baseline['total_time_min']} мин); оптимум "
            f"{','.join(optimal['planned_ids'])} "
            f"({optimal['urgent_count']} ср., {optimal['total_mass_kg']} кг, "
            f"{optimal['total_time_min']} мин); планы "
            f"{'совпадают' if case['same_plan'] else 'различаются'}."
        )


def main() -> None:
    shifts = json.loads(SHIFTS_PATH.read_text(encoding="utf-8"))
    if len(shifts) != 4:
        raise ValueError(f"Ожидалось 4 смены, получено {len(shifts)}.")
    for shift in shifts:
        if not 5 <= len(shift["points"]) <= 8:
            raise ValueError(
                f"{shift['id']}: ожидалось от 5 до 8 точек."
            )
        if [truck["id"] for truck in shift["trucks"]] != ["T1", "T2"]:
            raise ValueError(
                f"{shift['id']}: машины должны быть упорядочены как T1, T2."
            )
        PlanRequest(mode="dual", points=shift["points"], trucks=shift["trucks"])

    records = _run(shifts)
    if len(records) != 36:
        raise RuntimeError(f"Ожидалось 36 результатов, получено {len(records)}.")
    single_truck_comparison = _single_truck_comparison()
    _write_results(records, single_truck_comparison)
    _print_summary(records, single_truck_comparison)
    print(f"\nРезультаты записаны в {CSV_PATH} и {JSON_PATH}")


if __name__ == "__main__":
    main()