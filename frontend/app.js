(() => {
  "use strict";

  const API_BASE =
    window.location.protocol === "http:" &&
    window.location.hostname === "localhost" &&
    window.location.port === "8000"
      ? ""
      : "http://localhost:8000";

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
        ["id", "text", "w-[58px]"],
        ["name", "text", "w-[118px]"],
        ["material", "text", "w-[92px]"],
        ["fill_pct", "number", "w-[76px]"],
        ["mass_kg", "number", "w-[76px]"],
        ["time_min", "number", "w-[76px]"],
      ];
      const cells = fields.map(([field, type, width]) => {
        const numeric = type === "number" ? ' min="0" step="any"' : "";
        const urgencyBadge = field === "fill_pct"
          ? `<span class="urgency-badge ${urgent ? "" : "hidden"} ml-1 inline-flex whitespace-nowrap rounded-full bg-[#fff0ed] px-2 py-1 text-[9px] font-extrabold tracking-wide text-[#c45445]">СРОЧНО</span>`
          : "";
        return `<td class="px-3 py-2.5">
          <div class="flex items-center"><input class="table-input ${width} rounded-md border border-transparent bg-transparent px-2 py-1.5 text-xs font-semibold text-[#334238] transition hover:border-[#dce6d8] hover:bg-[#fbfcfa] focus:border-[#8eae88]" type="${type}" value="${escapeHtml(point[field])}" data-point-index="${index}" data-field="${field}"${numeric} aria-label="${escapeHtml(field)} точки ${escapeHtml(point.id)}">${urgencyBadge}</div>
        </td>`;
      }).join("");
      return `<tr data-point-row="${index}" class="transition hover:bg-[#fbfcfa]">
        ${cells}
        <td class="px-3 py-2.5 text-right"><button type="button" class="rounded-md p-1.5 text-[#9aa59b] transition hover:bg-[#fff0ed] hover:text-[#bd5146]" data-delete-index="${index}" aria-label="Удалить точку ${escapeHtml(point.id)}"><svg viewBox="0 0 20 20" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M4 6h12M8 6V4h4v2m-6 0 .7 10h6.6L14 6m-5 3v4m2-4v4"/></svg></button></td>
      </tr>`;
    }).join("");
    elements.count.textContent = `${state.points.length} ${state.points.length === 1 ? "точка" : state.points.length >= 2 && state.points.length <= 4 ? "точки" : "точек"}`;
  }

  function renderTruckSettings() {
    const activeKeys = state.mode === "single" ? ["truck_1"] : ["truck_1", "truck_2"];
    elements.settings.innerHTML = activeKeys.map((key) => {
      const truck = state.trucks[key];
      return `<div class="rounded-xl border border-[#e8eee5] bg-[#fbfcfa] p-4">
        <div class="mb-3 flex items-center justify-between">
          <span class="text-sm font-extrabold text-[#304a35]">${escapeHtml(truck.name)}</span>
          <span class="rounded-md bg-[#edf3e9] px-2 py-1 text-[10px] font-bold text-[#68806a]">${escapeHtml(truck.id)}</span>
        </div>
        <div class="grid grid-cols-2 gap-3">
          <label class="block"><span class="mb-1.5 block text-[10px] font-bold uppercase tracking-wide text-[#879288]">Масса, кг</span><input type="number" min="0" step="any" value="${escapeHtml(truck.max_mass_kg)}" data-truck-key="${key}" data-limit="max_mass_kg" class="w-full rounded-lg border border-[#e1e9de] bg-white px-3 py-2.5 text-sm font-bold text-[#273b2c] outline-none transition focus:border-[#83a87a] focus:ring-2 focus:ring-[#e5f0e0]"></label>
          <label class="block"><span class="mb-1.5 block text-[10px] font-bold uppercase tracking-wide text-[#879288]">Время, мин</span><input type="number" min="0" step="any" value="${escapeHtml(truck.max_time_min)}" data-truck-key="${key}" data-limit="max_time_min" class="w-full rounded-lg border border-[#e1e9de] bg-white px-3 py-2.5 text-sm font-bold text-[#273b2c] outline-none transition focus:border-[#83a87a] focus:ring-2 focus:ring-[#e5f0e0]"></label>
        </div>
      </div>`;
    }).join("");
    document.querySelectorAll(".mode-button").forEach((button) => {
      const active = button.dataset.mode === state.mode;
      button.className = `mode-button rounded-lg px-4 py-2 text-sm font-bold transition ${active ? "bg-white text-[#2e7140] shadow-sm" : "text-[#778479] hover:text-[#395d40]"}`;
      button.setAttribute("aria-pressed", String(active));
    });
    elements.heroMode.textContent = state.mode === "single" ? "1 машина" : "2 машины";
  }

  function renderInitialConditions(conditions) {
    if (!conditions) return "";
    const trucks = conditions.trucks.map((truck) =>
      `<span class="rounded-lg border border-[#e7ece4] bg-[#fafcf9] px-2.5 py-1.5 text-[10px] font-semibold text-[#68766a]">${escapeHtml(truck.id)} · ${formatNumber(truck.max_mass_kg)} кг / ${formatNumber(truck.max_time_min)} мин</span>`
    ).join("");
    return `<div class="flex flex-wrap items-center gap-2"><span class="mr-1 text-[10px] font-bold uppercase tracking-wider text-[#879387]">Условия расчёта</span><span class="rounded-lg border border-[#e7ece4] bg-[#fafcf9] px-2.5 py-1.5 text-[10px] font-semibold text-[#68766a]">${conditions.mode === "single" ? "1 машина" : "2 машины"}</span>${trucks}</div>`;
  }

  function progressBar(label, used, limit, remaining, tone) {
    const safeLimit = Number(limit) || 0;
    const safeUsed = Number(used) || 0;
    const percent = safeLimit > 0 ? Math.min(100, Math.max(0, (safeUsed / safeLimit) * 100)) : safeUsed > 0 ? 100 : 0;
    const color = tone === "time" ? "bg-[#7096bc]" : "bg-[#62a16c]";
    return `<div>
      <div class="mb-2 flex items-center justify-between gap-2"><span class="text-xs font-bold text-[#637166]">${label}</span><span class="text-xs font-extrabold tabular-nums text-[#2d3d31]">${formatNumber(used)} <span class="font-medium text-[#929c92]">/ ${formatNumber(limit)}</span></span></div>
      <div class="h-2 overflow-hidden rounded-full bg-[#edf1eb]"><div class="${color} h-full rounded-full transition-all" style="width:${percent}%"></div></div>
      <p class="mt-1.5 text-[10px] text-[#8a958a]">Остаток: <span class="font-bold tabular-nums text-[#657468]">${formatNumber(remaining)}</span></p>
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
      return `<li class="flex items-center justify-between gap-3 rounded-xl border ${isCompleted ? "border-[#d9ead9] bg-[#f5faf3]" : "border-[#edf0eb] bg-white"} px-3 py-2.5">
        <div class="flex min-w-0 items-center gap-2.5">
          <span class="grid h-7 w-7 shrink-0 place-items-center rounded-lg ${isCompleted ? "bg-[#e2f1df] text-[#43824d]" : "bg-[#f0f4ee] text-[#5b765f]"} text-[10px] font-extrabold">${escapeHtml(id)}</span>
          <span class="min-w-0"><span class="block truncate text-xs font-bold text-[#35463a]">${escapeHtml(point ? point.name : id)}</span><span class="block truncate text-[10px] text-[#8b978c]">${escapeHtml(point ? point.material : "Точка смены")}</span></span>
        </div>
        <button type="button" class="shrink-0 rounded-full px-2.5 py-1 text-[10px] font-bold transition ${isCompleted ? "bg-[#e2f1df] text-[#3d7b46] hover:bg-[#d4e9d1]" : "border border-[#e3eae1] text-[#6e7c70] hover:border-[#b8d2b4] hover:text-[#397244]"}" data-toggle-completed="${escapeHtml(truck.id)}" data-point-id="${escapeHtml(id)}">${isCompleted ? "✓ Выполнено · снять" : "Отметить выполненной"}</button>
      </li>`;
    }).join("");
    const exceeded = truck.limit_exceeded === true;
    const massExcess = truck.mass_excess_kg ?? truck.mass_excess ?? 0;
    const timeExcess = truck.time_excess_min ?? truck.time_excess ?? 0;
    const warning = exceeded ? `<div class="mb-4 rounded-xl border border-[#f1b6ae] bg-[#fff0ed] p-3.5">
      <div class="flex items-start gap-2.5"><span class="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-[#f9d4ce] text-xs font-black text-[#b23c31]">!</span><div><p class="text-xs font-extrabold text-[#a4382e]">Лимит превышен — новые точки заблокированы</p><p class="mt-1 text-[11px] leading-5 text-[#a84e43]">Перерасход: ${formatNumber(massExcess)} кг по массе · ${formatNumber(timeExcess)} мин по времени.</p></div></div>
    </div>` : "";
    return `<article class="overflow-hidden rounded-2xl border border-[#e2eae0] bg-white shadow-sm">
      <div class="flex items-center justify-between border-b border-[#edf1eb] px-5 py-4">
        <div class="flex items-center gap-3"><span class="grid h-10 w-10 place-items-center rounded-xl bg-[#edf4e9] text-[#47774d]"><svg viewBox="0 0 24 24" class="h-5 w-5" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 7h12v10H3zM15 11h3l3 3v3h-6z"/><circle cx="7" cy="19" r="1.5"/><circle cx="18" cy="19" r="1.5"/></svg></span><span><span class="block text-sm font-extrabold text-[#293d2e]">${escapeHtml(truck.name || `Машина ${index + 1}`)}</span><span class="block text-[10px] font-semibold uppercase tracking-wider text-[#8a968a]">${escapeHtml(truck.id || `T${index + 1}`)} · маршрут</span></span></div>
        <span class="rounded-full ${exceeded ? "bg-[#fff0ed] text-[#ae493e]" : "bg-[#edf4e9] text-[#557b59]"} px-2.5 py-1 text-[10px] font-extrabold">${ids.length} ${ids.length === 1 ? "точка" : "точек"}</span>
      </div>
      <div class="p-5">
        ${warning}
        <div class="grid gap-4 sm:grid-cols-2">
          ${progressBar("Загрузка по массе", truck.used_mass_kg, truck.max_mass_kg, truck.remaining_mass_kg, "mass")}
          ${progressBar("Время в рейсе", truck.used_time_min, truck.max_time_min, truck.remaining_time_min, "time")}
        </div>
        <div class="mt-5 border-t border-[#edf1eb] pt-4">
          <div class="mb-2.5 flex items-center justify-between"><h3 class="text-xs font-extrabold text-[#435347]">Точки в рейсе</h3><span class="text-[10px] text-[#96a096]">${ids.length ? "Отметьте выполнение по факту" : "Пока нет заездов"}</span></div>
          ${ids.length ? `<ul class="space-y-2">${stops}</ul>` : `<p class="rounded-xl bg-[#f8faf7] px-3 py-4 text-center text-xs text-[#99a299]">Для этой машины нет назначенных точек.</p>`}
        </div>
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
      return `<div class="rounded-2xl border border-[#dcebdd] bg-[#f5faf3] px-5 py-4"><p class="text-sm font-extrabold text-[#42774a]">Все точки распределены</p><p class="mt-1 text-xs text-[#78907b]">Отложенных заездов нет.</p></div>`;
    }
    const items = deferred.map((point) => {
      const urgent = point.is_urgent === true;
      const reason = reasonText(point.reason);
      return `<li class="flex items-start gap-3 rounded-xl border ${urgent ? "border-[#f2d3ce] bg-[#fff9f7]" : "border-[#edf0eb] bg-white"} p-3">
        <span class="grid h-8 w-8 shrink-0 place-items-center rounded-lg ${urgent ? "bg-[#fde9e5] text-[#ba5549]" : "bg-[#f0f3ee] text-[#7b897c]"} text-[10px] font-extrabold">${escapeHtml(point.id)}</span>
        <span class="min-w-0 flex-1"><span class="flex flex-wrap items-center gap-2"><span class="text-xs font-extrabold text-[#3d4c40]">${escapeHtml(point.name || point.id)}</span>${urgent ? '<span class="rounded-full bg-[#fbe6e2] px-2 py-0.5 text-[9px] font-extrabold text-[#b34e42]">СРОЧНО</span>' : ""}</span><span class="mt-1 block text-[10px] leading-4 ${urgent ? "font-bold text-[#a4493e]" : "text-[#879287]"}">${escapeHtml(reason)}</span></span>
      </li>`;
    }).join("");
    return `<div class="rounded-2xl border border-[#e2eae0] bg-white p-5 shadow-sm">
      <div class="mb-3 flex items-center justify-between"><div><p class="text-[10px] font-bold uppercase tracking-[.15em] text-[#879487]">Требуют внимания</p><h3 class="mt-1 text-sm font-extrabold text-[#344438]">Отложенные точки</h3></div><span class="rounded-full bg-[#f1f3ee] px-2.5 py-1 text-[10px] font-bold text-[#7b877c]">${deferred.length}</span></div>
      <ul class="space-y-2">${items}</ul>
    </div>`;
  }

  function renderPlan(plan, conditions) {
    const summary = plan.summary || {};
    const empty = summary.is_empty === true;
    const urgentCount = empty ? 0 : Number(summary.urgent_count || 0);
    const totalMass = empty ? 0 : Number(summary.total_mass_kg || 0);
    const totalTime = empty ? 0 : Number(summary.total_time_min || 0);
    const metrics = `<div class="grid grid-cols-3 gap-2 sm:gap-3">
      <div class="rounded-xl border border-[#e7ece4] bg-white px-3 py-3.5"><span class="block text-[9px] font-bold uppercase tracking-wider text-[#8a968a]">Срочные точки</span><span class="display mt-1.5 block text-2xl font-extrabold tabular-nums tracking-tight text-[#bd584b]">${formatNumber(urgentCount)}</span></div>
      <div class="rounded-xl border border-[#e7ece4] bg-white px-3 py-3.5"><span class="block text-[9px] font-bold uppercase tracking-wider text-[#8a968a]">Общая масса</span><span class="display mt-1.5 block text-2xl font-extrabold tabular-nums tracking-tight text-[#2c5637]">${formatNumber(totalMass)}<small class="ml-1 text-xs font-bold text-[#829083]">кг</small></span></div>
      <div class="rounded-xl border border-[#e7ece4] bg-white px-3 py-3.5"><span class="block text-[9px] font-bold uppercase tracking-wider text-[#8a968a]">Общее время</span><span class="display mt-1.5 block text-2xl font-extrabold tabular-nums tracking-tight text-[#2c5637]">${formatNumber(totalTime)}<small class="ml-1 text-xs font-bold text-[#829083]">мин</small></span></div>
    </div>`;
    const emptyCard = empty ? `<div class="rounded-2xl border border-[#e1e9dc] bg-white p-5 shadow-sm">
      <div class="flex items-start gap-3"><span class="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-[#f0f4ee] text-[#718072]"><svg viewBox="0 0 24 24" class="h-5 w-5" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8 12h8"/></svg></span><div><h3 class="text-sm font-extrabold text-[#344438]">Нет выполнимых заездов</h3><p class="mt-1 text-xs leading-5 text-[#7e8b80]">${escapeHtml(summary.empty_reason || "При заданных лимитах ни одна точка не может быть включена в рейс.")}</p></div></div>
    </div>` : "";
    const trucks = (plan.trucks || []).map(renderTruckCard).join("");
    const deferred = renderDeferred(plan.deferred || []);
    elements.result.innerHTML = `<section aria-label="Сводка и план">
      ${metrics}
      <div class="mt-3 rounded-xl border border-[#e7ece4] bg-white px-3 py-2.5">${renderInitialConditions(conditions)}</div>
      ${emptyCard}
      ${trucks ? `<div class="space-y-4">${trucks}</div>` : ""}
      ${deferred}
    </section>`;
    elements.status.textContent = empty ? "Нет заездов" : "План рассчитан";
    elements.status.className = `rounded-full px-3 py-1.5 text-[11px] font-bold ${empty ? "bg-[#f0f2ed] text-[#778176]" : "bg-[#e8f3e5] text-[#4c7b51]"}`;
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
    elements.calculate.querySelector("span").textContent = "Считаем план…";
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
        ? "Не удалось подключиться к API на localhost:8000. Проверьте, запущен ли сервер; последний корректный план сохранён."
        : error.message);
    } finally {
      if (requestNumber === state.requestNumber) {
        elements.calculate.disabled = false;
        elements.calculate.querySelector("span").textContent = "Рассчитать план";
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