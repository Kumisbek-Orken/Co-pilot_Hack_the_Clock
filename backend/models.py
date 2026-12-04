from __future__ import annotations

import math
from typing import Literal, Optional

from pydantic import BaseModel, Field, root_validator, validator


class Point(BaseModel):
    id: str
    name: str
    material: str
    fill_pct: float
    mass_kg: float
    time_min: float

    @validator("fill_pct")
    def validate_fill_pct(cls, value: float) -> float:
        if not 0 <= value <= 100:
            raise ValueError("Поле fill_pct должно быть в диапазоне от 0 до 100.")
        return value

    @validator("mass_kg")
    def validate_mass(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Поле mass_kg должно быть больше 0.")
        return value

    @validator("time_min")
    def validate_time(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Поле time_min должно быть больше 0.")
        return value


class Truck(BaseModel):
    id: str
    name: str
    max_mass_kg: float
    max_time_min: float
    completed_ids: list[str] = Field(default_factory=list)

    @validator("max_mass_kg")
    def validate_max_mass(cls, value: float) -> float:
        if not math.isfinite(value) or value < 0:
            raise ValueError("Поле max_mass_kg должно быть не меньше 0.")
        return value

    @validator("max_time_min")
    def validate_max_time(cls, value: float) -> float:
        if not math.isfinite(value) or value < 0:
            raise ValueError("Поле max_time_min должно быть не меньше 0.")
        return value


class PlanRequest(BaseModel):
    mode: Literal["single", "dual"]
    points: list[Point]
    trucks: list[Truck]

    @validator("points")
    def validate_unique_point_ids(cls, points: list[Point]) -> list[Point]:
        seen: set[str] = set()
        for index, point in enumerate(points):
            if point.id in seen:
                raise ValueError(
                    f"Поле points[{index}].id содержит повторяющийся id «{point.id}»."
                )
            seen.add(point.id)
        return points

    @root_validator(skip_on_failure=True)
    def validate_trucks_and_completed_ids(cls, values: dict) -> dict:
        mode = values.get("mode")
        trucks = values.get("trucks", [])
        points = values.get("points", [])
        expected_count = 1 if mode == "single" else 2
        if len(trucks) != expected_count:
            raise ValueError(
                f"Поле trucks должно содержать {expected_count} "
                f"{'машину' if expected_count == 1 else 'машины'} для режима {mode}."
            )

        point_ids = {point.id for point in points}
        completed_owner: dict[str, int] = {}
        for truck_index, truck in enumerate(trucks):
            for completed_id in truck.completed_ids:
                if completed_id not in point_ids:
                    raise ValueError(
                        f"Поле trucks[{truck_index}].completed_ids содержит "
                        f"несуществующий id «{completed_id}»."
                    )
                if completed_id in completed_owner:
                    previous_index = completed_owner[completed_id]
                    raise ValueError(
                        f"Поле trucks[{truck_index}].completed_ids: id "
                        f"«{completed_id}» уже указан в trucks[{previous_index}].completed_ids."
                    )
                completed_owner[completed_id] = truck_index
        return values


class PlanSummary(BaseModel):
    urgent_count: int
    total_mass_kg: float
    total_time_min: float
    is_empty: bool
    empty_reason: Optional[str] = None


class TruckPlan(BaseModel):
    id: str
    name: str
    max_mass_kg: float
    max_time_min: float
    completed_ids: list[str]
    planned_ids: list[str]
    all_ids: list[str]
    used_mass_kg: float
    used_time_min: float
    remaining_mass_kg: float
    remaining_time_min: float
    urgent_count: int
    limit_exceeded: bool
    mass_excess_kg: float
    time_excess_min: float


class DeferredPoint(BaseModel):
    id: str
    name: str
    is_urgent: bool
    reason: str


class PlanResponse(BaseModel):
    summary: PlanSummary
    trucks: list[TruckPlan]
    deferred: list[DeferredPoint]