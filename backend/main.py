from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.models import PlanRequest, PlanResponse, Point
from backend.solver import solve_plan


ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SHIFT_PATH = ROOT_DIR / "data" / "default_shift.json"
FRONTEND_DIR = ROOT_DIR / "frontend"

app = FastAPI(title="GreenTech — План вывоза вторсырья")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _field_path(location: tuple[Any, ...], message: str) -> str:
    if "Поле " in message:
        return (
            message.split("Поле ", 1)[1]
            .split(" ", 1)[0]
            .split(":", 1)[0]
            .rstrip(".")
        )
    parts = [str(part) for part in location if part not in ("body", "__root__")]
    if parts:
        path = parts[0]
        for part in parts[1:]:
            path += f"[{part}]" if part.isdigit() else f".{part}"
        return path
    return "request"


def _localized_message(error: dict[str, Any]) -> str:
    message = str(error.get("msg", ""))
    if "Поле " in message:
        return message[message.index("Поле ") :]

    error_type = error.get("type", "")
    if error_type == "missing" or error_type == "value_error.missing":
        return "Поле обязательно для заполнения."
    if error_type in ("int_parsing", "float_parsing", "type_error.integer", "type_error.float"):
        return "Значение поля должно быть числом."
    if error_type in ("string_type", "type_error.str"):
        return "Значение поля должно быть строкой."
    return "Некорректное значение поля."


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    _request: Request, exception: RequestValidationError
) -> JSONResponse:
    details = []
    for error in exception.errors():
        message = str(error.get("msg", ""))
        location = tuple(error.get("loc", ()))
        details.append(
            {
                "field": _field_path(location, message),
                "message": _localized_message(error),
            }
        )
    return JSONResponse(status_code=422, content={"detail": details})


@app.get("/api/default-shift", response_model=list[Point])
def get_default_shift() -> list[Point]:
    with DEFAULT_SHIFT_PATH.open(encoding="utf-8") as file:
        return json.load(file)


@app.post("/api/plan", response_model=PlanResponse)
def create_plan(payload: PlanRequest) -> PlanResponse:
    return solve_plan(payload)


if (FRONTEND_DIR / "index.html").is_file():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")