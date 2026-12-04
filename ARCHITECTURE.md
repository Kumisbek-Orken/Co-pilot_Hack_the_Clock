# ARCHITECTURE.md — GreenTech: План вывоза вторсырья (Hack The Clock)

## 1. Стек (максимально простой, без сборки)
- **Backend (`backend/`):** Python 3.10+, FastAPI, Uvicorn, Pydantic. Никаких внешних API и БД — состояние и пресеты хранятся в JSON-файлах и памяти/JSON на диске.
- **Frontend (`frontend/`):** Один файл `index.html` + `app.js` (Tailwind CSS через CDN, чистый Vanilla JS). Без React/Webpack, чтобы не тратить время на сборку.
- **Data (`data/`):** Отдельные JSON-файлы со стартовым набором и тестовыми сменами (отделено от логики по требованию кейса).

## 2. Структура папок (зоны ответственности)
```text
Co-pilot_Hack_the_Clock/
├── ARCHITECTURE.md
├── README.md
├── requirements.txt             # fastapi, uvicorn, pydantic
├── data/
│   ├── default_shift.json       # Стартовые точки A–D из условия кейса
│   └── experiment_shifts.json   # 4 смены по 5–8 точек для сравнительного эксперимента
├── backend/                     # Зона Оркена (логика, API, тесты, эксперимент)
│   ├── main.py                  # FastAPI сервер + раздача статики из frontend/
│   ├── models.py                # Pydantic-модели и валидация ввода
│   ├── solver.py                # Точный перебор: 1 машина (2^N), 2 машины (3^N), перепланирование
│   └── experiment.py            # Скрипт сравнения режимов A, B, C + эталон (12 прогонов -> CSV/JSON)
└── frontend/                    # Зона Азизхана (диспетчерская панель)
    ├── index.html               # Весь UI (Tailwind CDN)
    └── app.js                   # Логика интерфейса и fetch-запросы к backend
```

## 3. Бизнес-правила расчёта (`solver.py`)
1. **Валидация входа:**
   - Запрещены дубликаты `id`.
   - `fill_pct` строго в `[0, 100]`.
   - `mass_kg > 0` и `time_min > 0`.
   - Лимиты машин `max_mass_kg >= 0` и `max_time_min >= 0`.
   - При ошибке API возвращает HTTP 422 с указанием конкретного поля (`field`, `message`). Фронтенд показывает ошибку и **сохраняет последний корректный результат на экране**.
2. **Срочность:** `is_urgent = fill_pct >= 85`.
3. **Режим 1 машины (`mode = "single"`):**
   - Выполненные точки (`completed_ids`) фиксируются: их суммарная масса (`spent_mass`) и время (`spent_time`) всегда включены в итог.
   - Если `spent_mass > max_mass` или `spent_time > max_time`: флаг `limit_exceeded = true`, возвращаем `mass_excess` / `time_excess`, новые точки НЕ добавляются.
   - Иначе перебираем все подмножества (`2^N`) невыполненных точек, влезающих в остаток `(max_mass - spent_mass, max_time - spent_time)`.
   - Сортировка лучшего плана: `(-urgent_count, -total_mass, total_time, sorted_ids)`.
   - Для каждой отложенной **срочной** точки вычисляем причину: превышает остаток массы (`mass`), остаток времени (`time`), оба лимита (`both`) или заблокировано из-за превышения лимита (`limit_exceeded`).
4. **Режим 2 машин (`mode = "dual"`):**
   - У каждой машины (`truck_1`, `truck_2`) свои `max_mass_kg`, `max_time_min` и список `completed_ids`.
   - Проверка перерасхода для каждой машины отдельно.
   - Полный перебор (`3^N`) для свободных точек: `0` (пропустить), `1` (машина 1), `2` (машина 2).
   - Сортировка лучшего совместного плана: `(-total_urgent, -total_mass, total_time)`.

## 4. Контракт API

### `GET /api/default-shift`
Возвращает стартовую таблицу A–D из `data/default_shift.json`.

### `POST /api/plan`
**Запрос (JSON):**
```json
{
  "mode": "dual",
  "points": [
    {"id": "A", "name": "Корпус 1", "material": "Бумага", "fill_pct": 90, "mass_kg": 30, "time_min": 15},
    {"id": "B", "name": "Столовая", "material": "Пластик", "fill_pct": 95, "mass_kg": 20, "time_min": 20},
    {"id": "C", "name": "Общежитие", "material": "Стекло", "fill_pct": 88, "mass_kg": 25, "time_min": 15},
    {"id": "D", "name": "Корпус 2", "material": "Бумага", "fill_pct": 60, "mass_kg": 10, "time_min": 10}
  ],
  "trucks": [
    {"id": "T1", "name": "Машина 1", "max_mass_kg": 30, "max_time_min": 20, "completed_ids": []},
    {"id": "T2", "name": "Машина 2", "max_mass_kg": 45, "max_time_min": 35, "completed_ids": []}
  ]
}
```
*(Для `mode: "single"` в массиве `trucks` передаётся 1 объект).*

**Ответ (JSON 200 OK):**
```json
{
  "summary": {
    "urgent_count": 3,
    "total_mass_kg": 75,
    "total_time_min": 55,
    "is_empty": false,
    "empty_reason": null
  },
  "trucks": [
    {
      "id": "T1",
      "name": "Машина 1",
      "max_mass_kg": 30,
      "max_time_min": 20,
      "completed_ids": [],
      "planned_ids": ["A"],
      "all_ids": ["A"],
      "used_mass_kg": 30,
      "used_time_min": 15,
      "remaining_mass_kg": 0,
      "remaining_time_min": 5,
      "urgent_count": 1,
      "limit_exceeded": false,
      "mass_excess_kg": 0,
      "time_excess_min": 0
    },
    {
      "id": "T2",
      "name": "Машина 2",
      "max_mass_kg": 45,
      "max_time_min": 35,
      "completed_ids": [],
      "planned_ids": ["B", "C"],
      "all_ids": ["B", "C"],
      "used_mass_kg": 45,
      "used_time_min": 35,
      "remaining_mass_kg": 0,
      "remaining_time_min": 0,
      "urgent_count": 2,
      "limit_exceeded": false,
      "mass_excess_kg": 0,
      "time_excess_min": 0
    }
  ],
  "deferred": [
    {
      "id": "D",
      "name": "Корпус 2",
      "is_urgent": false,
      "reason": "Недостаточно оставшихся лимитов (масса/время)"
    }
  ]
}
```

## 5. Запуск локально
```bash
pip install -r requirements.txt
uvicorn backend.main:app --reload --port 8000
```
Открыть в браузере: `http://localhost:8000`
