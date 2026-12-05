(() => {
  "use strict";

  const API_BASE =
    window.location.protocol === "file:" ? "http://localhost:8000" : "";

  const DEFAULT_POINTS = [
    { id: "A", name: "Корпус 1", material: "Бумага", fill_pct: 90, mass_kg: 30, time_min: 15 },
    { id: "B", name: "Столовая", material: "Пластик", fill_pct: 95, mass_kg: 20, time_min: 20 },
    { id: "C", name: "Общежитие", material: "Стекло", fill_pct: 88, mass_kg: 25, time_min: 15 },
    { id: "D", name: "Корпус 2", material: "Бумага", fill_pct: 60, mass_kg: 10, time_min: 10 },
  ];

  const state = {
    points: DEFAULT_POINTS.map((point) => ({ ...point })),
    mode: "single",
    trucks: {
      truck_1: { id: "T1", name: "Машина 1", max_mass_kg: 50, max_time_min: 35, completed_ids: [] },
      truck_2: { id: "T2", name: "Машина 2", max_mass_kg: 45, max_time_min: 35, completed_ids: [] },
    },
    lastPlan: null,
    lastConditions: null,
    requestNumber: 0,
  };
  let userInteracted = false;

  const elements = {
    body: document.getElementById("points-table-body"),
    count: document.getElementById("point-count"),
    settings: document.getElementById("truck-settings"),
    calculate: document.getElementById("calculate-button"),
    error: document.getElementById("error-message"),
    notice: document.getElementById("notice-message"),
    result: document.getElementById("result-content"),
    status: document.getElementById("result-status"),
    heroMode: document.getElementById("hero-mode"),
  };

  const escapeHtml = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (character) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[character]);

  const formatNumber = (value) =>
    Number(value || 0).toLocaleString("ru-RU", { maximumFractionDigits: 2 });

  function showError(message) {
    elements.error.textContent = message;
    elements.error.classList.remove("hidden");
    elements.notice.classList.add("hidden");
  }

  function hideError() {
    elements.error.textContent = "";
    elements.error.classList.add("hidden");
  }

  function showNotice(message) {
    elements.notice.textContent = message;
    elements.notice.classList.remove("hidden");
  }

  function renderPoints() {
    elements.body.innerHTML = state.points.map((point, index) => {
      const urgent = Number(point.fill_pct) >= 85;
      const fields = [
        ["id", "text"],
        ["name", "text"],
        ["material", "text"],
        ["fill_pct", "number"],
        ["mass_kg", "number"],
        ["time_min", "number"],
      ];
      const cells = fields.map(([field, type]) => {
        const numeric = type === "number" ? ' min="0" step="any"' : "";
        const urgencyBadge = field === "fill_pct"
          ? `<span class="urgent-badge urgency-badge ${urgent ? "" : "hidden"}">Срочно</span>`
          : "";
        return `<td>
          <div class="field-wrap"><input class="table-input" type="${type}" value="${escapeHtml(point[field])}" data-point-index="${index}" data-field="${field}"${numeric} aria-label="${escapeHtml(field)} точки ${escapeHtml(point.id)}">${urgencyBadge}</div>
        </td>`;
      }).join("");
      return `<tr data-point-row="${index}">
        ${cells}
        <td><button type="button" class="remove-point" data-delete-index="${index}" aria-label="Удалить точку ${escapeHtml(point.id)}"><svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M4 6h12M8 6V4h4v2m-6 0 .7 10h6.6L14 6m-5 3v4m2-4v4"/></svg></button></td>
      </tr>`;
    }).join("");
    elements.count.textContent = `${state.points.length} ${state.points.length === 1 ? "точка" : state.points.length >= 2 && state.points.length <= 4 ? "точки" : "точек"}`;
  }

  function renderTruckSettings() {
    const activeKeys = state.mode === "single" ? ["truck_1"] : ["truck_1", "truck_2"];
    elements.settings.innerHTML = activeKeys.map((key) => {
      const truck = state.trucks[key];
      return `<div class="truck">
        <div class="row">
          <strong>${escapeHtml(truck.name)}</strong>
          <span class="tag">${escapeHtml(truck.id)}</span>
        </div>
        <div class="two">
          <label><span class="label">Масса, кг</span><input type="number" min="0" step="any" value="${escapeHtml(truck.max_mass_kg)}" data-truck-key="${key}" data-limit="max_mass_kg"></label>
          <label><span class="label">Время, мин</span><input type="number" min="0" step="any" value="${escapeHtml(truck.max_time_min)}" data-truck-key="${key}" data-limit="max_time_min"></label>
        </div>
      </div>`;
    }).join("");
    document.querySelectorAll(".mode-button").forEach((button) => {
      const active = button.dataset.mode === state.mode;
      button.className = `mode-button ${active ? "on" : ""}`;
      button.setAttribute("aria-pressed", String(active));
    });
    elements.heroMode.textContent = state.mode === "single" ? "1 машина" : "2 машины";
  }

  function renderInitialConditions(conditions) {
    if (!conditions) return "";
    const trucks = conditions.trucks.map((truck) =>
      `<span class="condition">${escapeHtml(truck.id)} · ${formatNumber(truck.max_mass_kg)} кг / ${formatNumber(truck.max_time_min)} мин</span>`
    ).join("");
    return `<span class="label">Условия расчёта</span><span class="condition">${conditions.mode === "single" ? "1 машина" : "2 машины"}</span>${trucks}`;
  }

  function progressBar(label, used, limit, remaining, tone) {
    const safeLimit = Number(limit) || 0;
    const safeUsed = Number(used) || 0;
    const percent = safeLimit > 0 ? Math.min(100, Math.max(0, (safeUsed / safeLimit) * 100)) : safeUsed > 0 ? 100 : 0;
    return `<div class="bar-item">
      <div class="bar-title"><span>${label}</span><strong>${formatNumber(used)} / ${formatNumber(limit)}</strong></div>
      <div class="bar"><div class="bar-fill ${tone === "time" ? "time" : ""}" style="width:${percent}%"></div></div>
      <small>Остаток: <strong>${formatNumber(remaining)}</strong></small>
    </div>`;
  }

  function renderTruckCard(truck, index) {
    const completed = Array.isArray(truck.completed_ids) ? truck.completed_ids : [];
    const assigned = Array.isArray(truck.all_ids) ? truck.all_ids : (truck.planned_ids || []);
    const ids = [...new Set([...assigned, ...completed])];
    const pointById = new Map(state.points.map((point) => [String(point.id), point]));
    const stops = ids.map((id) => {
      const point = pointById.get(String(id));
      const isCompleted = completed.includes(id);
      return `<li class="stop ${isCompleted ? "completed" : ""}">
        <span class="letter">${escapeHtml(id)}</span>
        <span class="stop-copy"><strong>${escapeHtml(point ? point.name : id)}</strong><small>${escapeHtml(point ? point.material : "Точка смены")}</small></span>
        <button type="button" class="completion-toggle ${isCompleted ? "completed" : ""}" data-toggle-completed="${escapeHtml(truck.id)}" data-point-id="${escapeHtml(id)}">${isCompleted ? "✓ Выполнено · снять" : "Отметить выполненной"}</button>
      </li>`;
    }).join("");
    const exceeded = truck.limit_exceeded === true;
    const massExcess = truck.mass_excess_kg ?? truck.mass_excess ?? 0;
    const timeExcess = truck.time_excess_min ?? truck.time_excess ?? 0;
    const warning = exceeded ? `<div class="limit-warning">
      <strong>Лимит превышен — новые точки заблокированы</strong>
      <p>Перерасход: ${formatNumber(massExcess)} кг по массе · ${formatNumber(timeExcess)} мин по времени.</p>
    </div>` : "";
    return `<article class="card truck-plan">
      <div class="truck-plan-header">
        <span class="truck-icon" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M3 7h12v10H3zM15 11h3l3 3v3h-6z"/><circle cx="7" cy="19" r="1.5"/><circle cx="18" cy="19" r="1.5"/></svg></span>
        <span class="truck-plan-title"><strong>${escapeHtml(truck.name || `Машина ${index + 1}`)}</strong><small>${escapeHtml(truck.id || `T${index + 1}`)} · маршрут</small></span>
        <span class="point-count">${ids.length} ${ids.length === 1 ? "точка" : "точек"}</span>
      </div>
      ${warning}
      <div class="bars">
          ${progressBar("Загрузка по массе", truck.used_mass_kg, truck.max_mass_kg, truck.remaining_mass_kg, "mass")}
          ${progressBar("Время в рейсе", truck.used_time_min, truck.max_time_min, truck.remaining_time_min, "time")}
      </div>
      <div class="stops">
        <div class="stops-heading">Точки в рейсе <span>${ids.length ? "· Отметьте выполнение по факту" : "· Пока нет заездов"}</span></div>
        ${ids.length ? `<ul>${stops}</ul>` : `<p class="empty-plan">Для этой машины нет назначенных точек.</p>`}
      </div>
    </article>`;
  }

  function reasonText(reason) {
    const translations = {
      mass: "не хватает лимита массы",
      time: "не хватает времени",
      both: "не хватает лимита массы и времени",
      limit_exceeded: "новые точки заблокированы: превышен лимит машины",
    };
    return translations[reason] || reason || "Не вошла в текущий план";
  }

  function renderDeferred(deferred) {
    if (!deferred.length) {
      return `<div class="card deferred-card"><strong>Все точки распределены</strong><p class="muted">Отложенных заездов нет.</p></div>`;
    }
    const items = deferred.map((point) => {
      const urgent = point.is_urgent === true;
      const reason = reasonText(point.reason);
      return `<li class="deferred-item ${urgent ? "urgent" : ""}">
        <span class="letter">${escapeHtml(point.id)}</span>
        <span><strong>${escapeHtml(point.name || point.id)} ${urgent ? '<span class="urgent-badge">Срочно</span>' : ""}</strong><p>${escapeHtml(reason)}</p></span>
      </li>`;
    }).join("");
    return `<div class="card deferred-card">
      <div class="row deferred-header"><div><div class="eyebrow">ТРЕБУЮТ ВНИМАНИЯ</div><h3>Отложенные точки</h3></div><span class="deferred-count">${deferred.length}</span></div>
      <ul>${items}</ul>
    </div>`;
  }

  function renderPlan(plan, conditions) {
    const summary = plan.summary || {};
    const empty = summary.is_empty === true;
    const urgentCount = empty ? 0 : Number(summary.urgent_count || 0);
    const totalMass = empty ? 0 : Number(summary.total_mass_kg || 0);
    const totalTime = empty ? 0 : Number(summary.total_time_min || 0);
    const metrics = `<div class="stats">
      <div class="stat-card"><span class="label">Срочные точки</span><strong style="color:var(--red)">${formatNumber(urgentCount)}</strong></div>
      <div class="stat-card"><span class="label">Общая масса</span><strong>${formatNumber(totalMass)}</strong><small>кг</small></div>
      <div class="stat-card"><span class="label">Общее время</span><strong>${formatNumber(totalTime)}</strong><small>мин</small></div>
    </div>`;
    const emptyCard = empty ? `<div class="card empty-plan">
      <h3>Нет выполнимых заездов</h3><p>${escapeHtml(summary.empty_reason || "При заданных лимитах ни одна точка не может быть включена в рейс.")}</p>
    </div>` : "";
    const trucks = (plan.trucks || []).map(renderTruckCard).join("");
    const deferred = renderDeferred(plan.deferred || []);
    elements.result.innerHTML = `<section aria-label="Сводка и план">
      ${metrics}
      <div class="conditions">${renderInitialConditions(conditions)}</div>
      ${emptyCard}
      ${trucks}
      ${deferred}
    </section>`;
    elements.status.textContent = empty ? "Нет заездов" : "План рассчитан";
    elements.status.className = `pill status ${empty ? "empty-status" : "ready"}`;
  }

  function validateAndBuildPayload() {
    const seenIds = new Set();
    const points = [];
    for (let index = 0; index < state.points.length; index += 1) {
      const point = state.points[index];
      const id = String(point.id ?? "").trim();
      const name = String(point.name ?? "").trim();
      const material = String(point.material ?? "").trim();
      if (!id) return { error: `Поле «ID» в строке ${index + 1}: укажите идентификатор точки.` };
      const normalizedId = id.toLocaleLowerCase("ru-RU");
      if (seenIds.has(normalizedId)) return { error: `Поле «ID»: найден дубликат «${id}». Укажите уникальный ID.` };
      seenIds.add(normalizedId);
      if (!name) return { error: `Поле «Название» точки ${id}: заполните название.` };
      if (!material) return { error: `Поле «Материал» точки ${id}: укажите материал.` };
      const fill = Number(point.fill_pct);
      const mass = Number(point.mass_kg);
      const time = Number(point.time_min);
      if (String(point.fill_pct).trim() === "" || !Number.isFinite(fill) || fill < 0 || fill > 100) return { error: `Поле «Заполнение (%)» точки ${id}: введите число от 0 до 100.` };
      if (String(point.mass_kg).trim() === "" || !Number.isFinite(mass) || mass <= 0) return { error: `Поле «Масса (кг)» точки ${id}: значение должно быть больше 0.` };
      if (String(point.time_min).trim() === "" || !Number.isFinite(time) || time <= 0) return { error: `Поле «Время заезда (мин)» точки ${id}: значение должно быть больше 0.` };
      points.push({ id, name, material, fill_pct: fill, mass_kg: mass, time_min: time });
    }

    const activeKeys = state.mode === "single" ? ["truck_1"] : ["truck_1", "truck_2"];
    const trucks = [];
    for (const key of activeKeys) {
      const truck = state.trucks[key];
      const mass = Number(truck.max_mass_kg);
      const time = Number(truck.max_time_min);
      if (String(truck.max_mass_kg).trim() === "" || !Number.isFinite(mass) || mass < 0) return { error: `Поле «Лимит массы» машины ${truck.id}: укажите число не меньше 0.` };
      if (String(truck.max_time_min).trim() === "" || !Number.isFinite(time) || time < 0) return { error: `Поле «Лимит времени» машины ${truck.id}: укажите число не меньше 0.` };
      trucks.push({
        id: truck.id,
        name: truck.name,
        max_mass_kg: mass,
        max_time_min: time,
        completed_ids: [...truck.completed_ids],
      });
    }
    return { payload: { mode: state.mode, points, trucks } };
  }

  function serverErrorMessage(body) {
    const detail = body && body.detail;
    const fieldLabels = {
      fill_pct: "Заполнение (%)",
      mass_kg: "Масса (кг)",
      time_min: "Время заезда (мин)",
      id: "ID",
      name: "Название",
      material: "Материал",
      max_mass_kg: "Лимит массы (кг)",
      max_time_min: "Лимит времени (мин)",
      completed_ids: "Выполненные точки",
      mode: "Режим",
    };
    if (Array.isArray(detail)) {
      const first = detail[0] || {};
      const location = Array.isArray(first.loc) ? first.loc.slice(1) : [];
      const field = [...location].reverse().find((part) => typeof part === "string");
      const fieldName = fieldLabels[field] || field || first.field || "ввод";
      const index = location.find((part) => Number.isInteger(part));
      const point = location.includes("points") && index !== undefined ? ` точки ${index + 1}` : "";
      return `Сервер отклонил поле «${fieldName}»${point}: ${first.msg || first.message || "проверьте значение."}`;
    }
    if (detail && typeof detail === "object") {
      const field = detail.field || detail.loc || "ввод";
      const name = Array.isArray(field) ? field.slice(-1)[0] : field;
      return `Сервер отклонил поле «${fieldLabels[name] || name}»: ${detail.message || detail.msg || "проверьте значение."}`;
    }
    return typeof detail === "string" ? `Ошибка ввода: ${detail}` : "Сервер не принял данные. Проверьте поля и повторите расчёт.";
  }

  async function calculatePlan() {
    const validated = validateAndBuildPayload();
    if (validated.error) {
      showError(validated.error);
      return;
    }
    hideError();
    const requestNumber = ++state.requestNumber;
    const conditions = {
      mode: validated.payload.mode,
      trucks: validated.payload.trucks.map((truck) => ({ ...truck })),
    };
    elements.calculate.disabled = true;
    elements.calculate.querySelector(".button-label").textContent = "Считаем план…";
    try {
      const response = await fetch(`${API_BASE}/api/plan`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(validated.payload),
      });
      let body;
      try {
        body = await response.json();
      } catch {
        body = null;
      }
      if (!response.ok) {
        if (response.status === 422) throw new Error(serverErrorMessage(body));
        throw new Error(`Ошибка API (${response.status}). Последний корректный план сохранён.`);
      }
      if (!body || typeof body !== "object" || !body.summary || !Array.isArray(body.trucks)) {
        throw new Error("Сервер вернул некорректный формат плана. Последний корректный план сохранён.");
      }
      if (requestNumber !== state.requestNumber) return;
      state.lastPlan = body;
      state.lastConditions = conditions;
      renderPlan(body, conditions);
    } catch (error) {
      if (requestNumber !== state.requestNumber) return;
      showError(error instanceof TypeError
        ? "Не удалось подключиться к API. Проверьте, запущен ли сервер; последний корректный план сохранён."
        : error.message);
    } finally {
      if (requestNumber === state.requestNumber) {
        elements.calculate.disabled = false;
        elements.calculate.querySelector(".button-label").textContent = "Рассчитать план";
      }
    }
  }

  function resetToDefault() {
    state.points = DEFAULT_POINTS.map((point) => ({ ...point }));
    state.mode = "single";
    state.trucks.truck_1 = {
      id: "T1", name: "Машина 1", max_mass_kg: 50, max_time_min: 35, completed_ids: [],
    };
    state.trucks.truck_2 = {
      id: "T2", name: "Машина 2", max_mass_kg: 45, max_time_min: 35, completed_ids: [],
    };
    renderPoints();
    renderTruckSettings();
  }

  function applyPreset(preset) {
    userInteracted = true;
    resetToDefault();
    if (preset === "compressed") {
      state.trucks.truck_1.max_time_min = 30;
    } else if (preset === "empty") {
      state.trucks.truck_1.max_time_min = 9;
    } else if (preset === "dual") {
      state.mode = "dual";
      state.trucks.truck_1.max_mass_kg = 30;
      state.trucks.truck_1.max_time_min = 20;
    } else if (preset === "breakdown") {
      state.mode = "dual";
      state.trucks.truck_1.max_mass_kg = 30;
      state.trucks.truck_1.max_time_min = 20;
      state.trucks.truck_1.completed_ids = ["A"];
      state.trucks.truck_2.max_mass_kg = 45;
      state.trucks.truck_2.max_time_min = 25;
    } else if (preset === "overrun") {
      state.trucks.truck_1.max_mass_kg = 25;
      state.trucks.truck_1.completed_ids = ["A"];
    }
    renderTruckSettings();
    hideError();
    calculatePlan();
  }

  document.querySelectorAll(".mode-button").forEach((button) => {
    button.addEventListener("click", () => {
      userInteracted = true;
      state.mode = button.dataset.mode;
      renderTruckSettings();
    });
  });

  document.querySelectorAll(".preset-button").forEach((button) => {
    button.addEventListener("click", () => applyPreset(button.dataset.preset));
  });

  elements.calculate.addEventListener("click", () => {
    userInteracted = true;
    calculatePlan();
  });

  document.getElementById("add-point-button").addEventListener("click", () => {
    userInteracted = true;
    const used = new Set(state.points.map((point) => String(point.id).toLocaleLowerCase("ru-RU")));
    let number = 1;
    while (used.has(`e${number}`)) number += 1;
    state.points.push({
      id: `E${number}`,
      name: "Новая точка",
      material: "Бумага",
      fill_pct: 0,
      mass_kg: 1,
      time_min: 1,
    });
    renderPoints();
    const lastIdInput = elements.body.querySelector("tr:last-child input[data-field='id']");
    if (lastIdInput) {
      lastIdInput.focus();
      lastIdInput.select();
    }
  });

  elements.body.addEventListener("input", (event) => {
    const input = event.target.closest("[data-point-index][data-field]");
    if (!input) return;
    userInteracted = true;
    const index = Number(input.dataset.pointIndex);
    const field = input.dataset.field;
    if (!state.points[index]) return;
    state.points[index][field] = input.value;
    if (field === "fill_pct") {
      const badge = input.closest("tr").querySelector(".urgency-badge");
      badge.classList.toggle("hidden", !(Number(input.value) >= 85));
    }
  });

  elements.body.addEventListener("click", (event) => {
    const button = event.target.closest("[data-delete-index]");
    if (!button) return;
    userInteracted = true;
    state.points.splice(Number(button.dataset.deleteIndex), 1);
    renderPoints();
  });

  elements.settings.addEventListener("input", (event) => {
    const input = event.target.closest("[data-truck-key][data-limit]");
    if (!input) return;
    userInteracted = true;
    state.trucks[input.dataset.truckKey][input.dataset.limit] = input.value;
  });

  elements.result.addEventListener("click", (event) => {
    const button = event.target.closest("[data-toggle-completed]");
    if (!button) return;
    userInteracted = true;
    const truck = Object.values(state.trucks).find((item) => item.id === button.dataset.toggleCompleted);
    if (!truck) return;
    const id = button.dataset.pointId;
    if (truck.completed_ids.includes(id)) {
      truck.completed_ids = truck.completed_ids.filter((completedId) => completedId !== id);
    } else {
      truck.completed_ids.push(id);
    }
    calculatePlan();
  });

  async function loadDefaultShift() {
    try {
      const response = await fetch(`${API_BASE}/api/default-shift`);
      if (!response.ok) throw new Error(`Ошибка API (${response.status})`);
      const data = await response.json();
      const points = Array.isArray(data) ? data : data.points;
      if (!Array.isArray(points)) throw new Error("Сервер вернул данные без списка точек.");
      if (userInteracted) return;
      state.points = points.map((point) => ({ ...point }));
      renderPoints();
      await calculatePlan();
    } catch {
      if (userInteracted) return;
      state.points = DEFAULT_POINTS.map((point) => ({ ...point }));
      renderPoints();
      showNotice("API пока недоступен. Загружены резервные стартовые точки A–D; после запуска сервера рассчитайте план.");
    }
  }

  renderPoints();
  renderTruckSettings();
  loadDefaultShift();
})();