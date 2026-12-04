from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from backend.main import app
from backend.models import PlanRequest
from backend.solver import solve_plan


def points_default() -> list[dict]:
    return [
        {
            "id": "A",
            "name": "Корпус 1",
            "material": "Бумага",
            "fill_pct": 90,
            "mass_kg": 30,
            "time_min": 15,
        },
        {
            "id": "B",
            "name": "Столовая",
            "material": "Пластик",
            "fill_pct": 95,
            "mass_kg": 20,
            "time_min": 20,
        },
        {
            "id": "C",
            "name": "Общежитие",
            "material": "Стекло",
            "fill_pct": 88,
            "mass_kg": 25,
            "time_min": 15,
        },
        {
            "id": "D",
            "name": "Корпус 2",
            "material": "Бумага",
            "fill_pct": 60,
            "mass_kg": 10,
            "time_min": 10,
        },
    ]


def truck(
    truck_id: str,
    max_mass: float,
    max_time: float,
    completed_ids: list[str] | None = None,
) -> dict:
    return {
        "id": truck_id,
        "name": truck_id,
        "max_mass_kg": max_mass,
        "max_time_min": max_time,
        "completed_ids": completed_ids or [],
    }


def calculate(mode: str, trucks: list[dict], points: list[dict] | None = None) -> dict:
    request = PlanRequest(
        mode=mode,
        points=points if points is not None else points_default(),
        trucks=trucks,
    )
    result = solve_plan(request)
    if hasattr(result, "model_dump"):
        return result.model_dump()
    return result.dict()


class PlanControlTests(unittest.TestCase):
    def test_control_1_single_two_urgent_points(self) -> None:
        result = calculate("single", [truck("T1", 50, 35)])
        self.assertEqual(result["trucks"][0]["planned_ids"], ["A", "B"])
        self.assertEqual(result["summary"]["urgent_count"], 2)
        self.assertEqual(result["summary"]["total_mass_kg"], 50)
        self.assertEqual(result["summary"]["total_time_min"], 35)
        self.assertEqual(result["deferred"][0]["id"], "C")
        self.assertEqual(
            result["deferred"][0]["reason"],
            "Недостаточно остатка массы и времени.",
        )

    def test_control_2_single_best_feasible_plan(self) -> None:
        result = calculate("single", [truck("T1", 50, 30)])
        self.assertEqual(result["trucks"][0]["planned_ids"], ["A", "D"])
        self.assertEqual(result["summary"]["urgent_count"], 1)
        self.assertEqual(result["summary"]["total_mass_kg"], 40)
        self.assertEqual(result["summary"]["total_time_min"], 25)

    def test_control_3_empty_plan(self) -> None:
        result = calculate("single", [truck("T1", 50, 9)])
        self.assertTrue(result["summary"]["is_empty"])
        self.assertEqual(result["summary"]["total_mass_kg"], 0)
        self.assertEqual(result["summary"]["total_time_min"], 0)
        self.assertTrue(result["summary"]["empty_reason"])

    def test_control_4_replanning_and_over_limit_completion(self) -> None:
        first = calculate("single", [truck("T1", 50, 30, ["A"])])
        self.assertEqual(first["trucks"][0]["all_ids"], ["A", "D"])
        self.assertEqual(first["trucks"][0]["used_mass_kg"], 40)
        self.assertEqual(first["trucks"][0]["used_time_min"], 25)

        over_limit = calculate("single", [truck("T1", 25, 30, ["A"])])
        route = over_limit["trucks"][0]
        self.assertTrue(route["limit_exceeded"])
        self.assertEqual(route["mass_excess_kg"], 5)
        self.assertEqual(route["time_excess_min"], 0)
        self.assertEqual(route["planned_ids"], [])
        self.assertEqual(route["all_ids"], ["A"])

    def test_control_5_dual_full_plan(self) -> None:
        result = calculate(
            "dual",
            [truck("T1", 30, 20), truck("T2", 45, 35)],
        )
        self.assertEqual(result["trucks"][0]["planned_ids"], ["A"])
        self.assertEqual(result["trucks"][1]["planned_ids"], ["B", "C"])
        self.assertEqual(result["summary"]["urgent_count"], 3)
        self.assertEqual(result["summary"]["total_mass_kg"], 75)
        self.assertEqual(result["summary"]["total_time_min"], 50)

    def test_control_6_dual_plan_after_t2_time_limit_reduction(self) -> None:
        points = [
            {**points_default()[0], "mass_kg": 30, "time_min": 15},
            {
                **points_default()[1],
                "fill_pct": 50,
                "mass_kg": 40,
                "time_min": 20,
            },
            {**points_default()[2], "mass_kg": 25, "time_min": 20},
            {
                **points_default()[3],
                "fill_pct": 90,
                "mass_kg": 40,
                "time_min": 5,
            },
        ]
        result = calculate(
            "dual",
            [
                truck("T1", 30, 20, ["A"]),
                truck("T2", 80, 25),
            ],
            points,
        )
        self.assertFalse(result["trucks"][0]["limit_exceeded"])
        self.assertEqual(result["trucks"][0]["all_ids"], ["A"])
        self.assertEqual(result["trucks"][1]["planned_ids"], ["C", "D"])
        self.assertEqual(result["trucks"][1]["used_mass_kg"], 65)
        self.assertEqual(result["trucks"][1]["used_time_min"], 25)
        self.assertEqual(result["trucks"][1]["urgent_count"], 2)

    def test_dual_over_limit_truck_does_not_block_the_other_truck(self) -> None:
        result = calculate(
            "dual",
            [
                truck("T1", 25, 30, ["A"]),
                truck("T2", 45, 35),
            ],
        )
        self.assertTrue(result["trucks"][0]["limit_exceeded"])
        self.assertEqual(result["trucks"][0]["planned_ids"], [])
        self.assertEqual(result["trucks"][1]["planned_ids"], ["B", "C"])

    def test_api_validation_is_localized_and_includes_field(self) -> None:
        client = TestClient(app)
        payload = {
            "mode": "single",
            "points": points_default()
            + [{**points_default()[0], "name": "Дубликат"}],
            "trucks": [truck("T1", 50, 30)],
        }
        response = client.post("/api/plan", json=payload)
        self.assertEqual(response.status_code, 422)
        error = response.json()["detail"][0]
        self.assertEqual(error["field"], "points[4].id")
        self.assertIn("повторяющийся id", error["message"])

        invalid_fill = {
            "mode": "single",
            "points": [{**points_default()[0], "fill_pct": 101}],
            "trucks": [truck("T1", 50, 30)],
        }
        response = client.post("/api/plan", json=invalid_fill)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"][0]["field"], "fill_pct")
        self.assertIn("0 до 100", response.json()["detail"][0]["message"])

        duplicate_completion = {
            "mode": "dual",
            "points": points_default(),
            "trucks": [
                truck("T1", 50, 30, ["A"]),
                truck("T2", 50, 30, ["A"]),
            ],
        }
        response = client.post("/api/plan", json=duplicate_completion)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.json()["detail"][0]["field"],
            "trucks[1].completed_ids",
        )
        self.assertIn("уже указан", response.json()["detail"][0]["message"])

        invalid_mass = {
            "mode": "single",
            "points": [{**points_default()[0], "mass_kg": 0}],
            "trucks": [truck("T1", 50, 30)],
        }
        response = client.post("/api/plan", json=invalid_mass)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"][0]["field"], "mass_kg")
        self.assertIn("больше 0", response.json()["detail"][0]["message"])

        invalid_time = {
            "mode": "single",
            "points": [{**points_default()[0], "time_min": 0}],
            "trucks": [truck("T1", 50, 30)],
        }
        response = client.post("/api/plan", json=invalid_time)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"][0]["field"], "time_min")
        self.assertIn("больше 0", response.json()["detail"][0]["message"])

        invalid_truck_limit = {
            "mode": "single",
            "points": points_default(),
            "trucks": [truck("T1", -1, 30)],
        }
        response = client.post("/api/plan", json=invalid_truck_limit)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"][0]["field"], "max_mass_kg")
        self.assertIn("не меньше 0", response.json()["detail"][0]["message"])

        unknown_completion = {
            "mode": "single",
            "points": points_default(),
            "trucks": [truck("T1", 50, 30, ["UNKNOWN"])],
        }
        response = client.post("/api/plan", json=unknown_completion)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.json()["detail"][0]["field"],
            "trucks[0].completed_ids",
        )
        self.assertIn("несуществующий id", response.json()["detail"][0]["message"])

    def test_default_shift_api_returns_four_points(self) -> None:
        response = TestClient(app).get(
            "/api/default-shift",
            headers={"Origin": "http://localhost:3000"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], "*")
        self.assertEqual([point["id"] for point in response.json()], ["A", "B", "C", "D"])


if __name__ == "__main__":
    unittest.main()
