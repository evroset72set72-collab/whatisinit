"use strict";

/* Адрес сервера. Пусто — страница и API на одном адресе (локальный запуск). Для GitHub Pages впишите адрес сервера в config.js. */
const API_BASE = String(window.INCI_API || "").replace(/\/$/, "");

/* ---------- справочники ---------- */

const SEV_LABEL = { high: "высокий риск", medium: "обратите внимание", low: "слабый сигнал" };
const CATEGORY_RU = {
  solvent: "растворитель", humectant: "увлажнитель", active: "активный компонент",
  emollient: "смягчающий компонент", emulsifier: "эмульгатор", preservative: "консервант",
  surfactant: "очищающее вещество (ПАВ)", thickener: "загуститель", antioxidant: "антиоксидант",
  ph_adjuster: "регулятор кислотности", fragrance: "ароматическое вещество",
  essential_oil: "эфирное масло", botanical: "растительный экстракт", uv_filter: "УФ-фильтр",
  chelator: "комплексообразователь", other: "прочее",
};
const SKIN_RU = { normal: "нормальная", dry: "сухая", oily: "жирная", combination: "комбинированная" };
const AVOID_RU = {
  fragrance: "без отдушек", essential_oils: "без эфирных масел", drying_alcohol: "без сушащего спирта",
  sulfates: "без сульфатов", parabens: "без парабенов", silicones: "без силиконов",
  mineral_oils: "без минеральных масел", formaldehyde_releasers: "без формальдегидов",
};
const EXAMPLE =
  "Состав: Aqua, Glycerin, Cocos Nucifera Oil, Cetearyl Alcohol, Niacinamide, Parfum, Limonene, " +
  "Linalool, Phenoxyethanol, Panthenol, Alcohol Denat., Tocopherol, Methylisothiazolinone.";
const STORAGE_KEY = "inci-profile-v1";

/* ---------- элементы ---------- */

const $ = (id) => document.getElementById(id);
const el = {
  form: $("form"), text: $("text"), submit: $("submitBtn"), photoBtn: $("photoBtn"), photoInput: $("photoInput"),
  example: $("exampleBtn"), error: $("error"), result: $("result"), category: $("category"),
  sensitive: $("sensitive"), acne: $("acne"), pregnant: $("pregnant"),
  allergenInput: $("allergenInput"), addAllergen: $("addAllergen"), allergenTags: $("allergenTags"),
  profileBox: $("profileBox"), profileSummary: $("profileSummary"), privacy: $("privacyNote"),
};

let allergens = [];
let lastResult = null;
let selectedPos = null;

/* ---------- безопасное создание DOM (весь пользовательский текст — только через textContent) ---------- */

function h(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return node;
}

/* ---------- профиль ---------- */

function skinValue() {
  const r = document.querySelector('input[name="skin"]:checked');
  return r ? r.value : "normal";
}
function ptypeValue() {
  const r = document.querySelector('input[name="ptype"]:checked');
  return r ? r.value : "unknown";
}
function avoidValues() {
  return [...document.querySelectorAll("#avoidChips input:checked")].map((i) => i.value);
}

function getProfile() {
  return {
    skin_type: skinValue(),
    sensitive: el.sensitive.checked,
    acne_prone: el.acne.checked,
    pregnant_or_nursing: el.pregnant.checked,
    avoid: avoidValues(),
    allergens: [...allergens],
  };
}

function profileSummaryText(p) {
  const parts = [SKIN_RU[p.skin_type]];
  if (p.sensitive) parts.push("чувствительная");
  if (p.acne_prone) parts.push("склонна к высыпаниям");
  if (p.pregnant_or_nursing) parts.push("беременность или кормление");
  parts.push(...p.avoid.map((a) => AVOID_RU[a]));
  if (p.allergens.length) parts.push("аллергены: " + p.allergens.join(", "));
  return parts.join(", ");
}

function saveProfile() {
  const p = getProfile();
  el.profileSummary.textContent = profileSummaryText(p);
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(p)); } catch (_) { /* хранилище может быть недоступно */ }
}

function loadProfile() {
  let p = null;
  try { p = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null"); } catch (_) { p = null; }
  if (!p || typeof p !== "object") return false;
  const skin = document.querySelector(`input[name="skin"][value="${CSS.escape(String(p.skin_type))}"]`);
  if (skin) skin.checked = true;
  el.sensitive.checked = !!p.sensitive;
  el.acne.checked = !!p.acne_prone;
  el.pregnant.checked = !!p.pregnant_or_nursing;
  const avoid = Array.isArray(p.avoid) ? p.avoid : [];
  document.querySelectorAll("#avoidChips input").forEach((i) => { i.checked = avoid.includes(i.value); });
  allergens = Array.isArray(p.allergens) ? p.allergens.filter((a) => typeof a === "string").slice(0, 20) : [];
  return true;
}

function renderAllergens() {
  el.allergenTags.replaceChildren(
    ...allergens.map((a, idx) =>
      h("li", {}, a,
        h("button", { type: "button", "aria-label": `Удалить аллерген «${a}»`, onclick: () => {
          allergens.splice(idx, 1); renderAllergens(); saveProfile();
        } }, "×")),
    ),
  );
}

function addAllergen() {
  const raw = el.allergenInput.value.split(",").map((s) => s.trim()).filter((s) => s.length >= 2);
  for (const a of raw) {
    if (allergens.length >= 20) break;
    if (!allergens.some((x) => x.toLowerCase() === a.toLowerCase())) allergens.push(a.slice(0, 60));
  }
  el.allergenInput.value = "";
  renderAllergens();
  saveProfile();
}

/* ---------- связь с сервером (или с браузерным движком) ---------- */

async function parseError(res) {
  try {
    const j = await res.json();
    if (typeof j.detail === "string") return j.detail;
    if (Array.isArray(j.detail) && j.detail.length) return "Проверьте введённые данные: " + (j.detail[0].msg || "ошибка в запросе");
  } catch (_) { /* не JSON */ }
  return `Сервер вернул ошибку (${res.status}). Попробуйте ещё раз.`;
}

async function jsonOrThrow(res) {
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

const postJson = (path, body) => fetch(API_BASE + path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
}).then(jsonOrThrow);

const serverBackend = {
  analyze: (payload) => postJson("/api/analyze", payload),
  analyzeImage(file, profile, common) {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("profile", JSON.stringify(profile));
    fd.append("product_type", common.product_type);
    if (common.product_category) fd.append("product_category", common.product_category);
    fd.append("with_explanation", "true");
    return fetch(API_BASE + "/api/analyze-image", { method: "POST", body: fd }).then(jsonOrThrow);
  },
  ask: (question) => postJson("/api/ask", { question }),
  feedback: (payload) => postJson("/api/feedback", payload),
  health: () => fetch(API_BASE + "/api/health").then((r) => r.json()),
};

// В браузерной версии (tools/build_static.py) подключается static-backend.js, и расчёт идёт на устройстве.
const backend = window.INCI_MODE === "static" && window.staticBackend ? window.staticBackend : serverBackend;

/* ---------- запрос ---------- */

function showError(msg) {
  el.error.textContent = msg;
  el.error.hidden = !msg;
}

function setBusy(busy) {
  el.submit.disabled = busy;
  el.photoBtn.disabled = busy;
  el.submit.textContent = busy ? "Проверяем…" : "Проверить состав";
  el.result.setAttribute("aria-busy", busy ? "true" : "false");
}

async function send(run) {
  setBusy(true);
  showError("");
  el.result.replaceChildren(h("p", { class: "skeleton" }, "Разбираем состав…"));
  try {
    const data = await run();
    renderResult(data);
    if (data.extracted_text) el.text.value = data.extracted_text;
  } catch (e) {
    el.result.replaceChildren();
    showError(e instanceof TypeError ? "Нет связи с сервером. Проверьте подключение и повторите." : e.message);
  } finally {
    setBusy(false);
  }
}

function commonFields() {
  return { product_type: ptypeValue(), product_category: el.category.value || null, with_explanation: true };
}

function analyzeText() {
  const text = el.text.value.trim();
  if (text.length < 2) {
    showError("Вставьте состав с упаковки или загрузите фото этикетки.");
    el.text.focus();
    return;
  }
  send(() => backend.analyze({ text, profile: getProfile(), ...commonFields() }));
}

function analyzeImage(file) {
  send(() => backend.analyzeImage(file, getProfile(), commonFields()));
}

/* ---------- отображение результата ---------- */

function flagsFor(item) {
  return (lastResult?.flags || []).filter((f) => f.positions.includes(item.position));
}

function renderResult(r) {
  lastResult = r;
  const flagged = r.items.filter((i) => i.severity);
  const order = { high: 3, medium: 2, low: 1 };
  flagged.sort((a, b) => order[b.severity] - order[a.severity] || a.position - b.position);
  selectedPos = flagged.length ? flagged[0].position : (r.items[0] ? r.items[0].position : null);

  const verdict = h("section", { class: "verdict", "data-v": r.verdict },
    h("h2", { text: r.verdict_title }),
    h("p", { text: r.verdict_reason }),
    h("p", { class: "meta", text: `Проверено ингредиентов: ${r.recognized_items} из ${r.total_items}` +
      (r.ocr_confidence != null ? `. Уверенность распознавания фото: ${Math.round(r.ocr_confidence)}%` : "") }),
  );

  const parts = [verdict];

  if (r.explanation) {
    parts.push(h("div", { class: "explain" },
      h("p", { text: r.explanation.summary }),
      r.explanation.source === "llm"
        ? h("span", { class: "source", text: "Пояснение написано ИИ по найденным правилам. Вердикт определяют правила, а не ИИ." })
        : null,
    ));
  }

  // Главный элемент: состав сплошным текстом с подсветкой; нажатие на слово открывает разбор.
  parts.push(h("h3", { text: "Состав с отметками" }));
  parts.push(h("ul", { class: "legend", "aria-label": "Обозначения" },
    h("li", {}, h("i", { class: "m-high" }), "высокий риск"),
    h("li", {}, h("i", { class: "m-med" }), "обратите внимание"),
    h("li", {}, h("i", { class: "m-low" }), "слабый сигнал"),
    h("li", {}, h("i", { class: "l-none" }), "нет в базе или название неуверенное"),
  ));
  parts.push(buildLabel(r));
  parts.push(h("div", { id: "detail", "aria-live": "polite" }));

  if (r.flags.length) {
    parts.push(h("h3", { text: `Все отметки (${r.flags.length})` }));
    parts.push(h("ul", { class: "flag-list" }, r.flags.map((f) => {
      const item = r.items.find((i) => f.positions.includes(i.position));
      return h("li", {}, h("button", { type: "button", onclick: () => item && selectItem(item.position, true) },
        h("span", { class: `badge sev-${f.severity}`, text: SEV_LABEL[f.severity] }),
        h("strong", { text: f.name + (f.tentative ? " (под вопросом)" : "") }),
        h("span", { class: "why", text: f.reasons[0] }),
      ));
    })));
  }

  if (r.notes.length) {
    parts.push(h("h3", { text: "На что обратить внимание" }));
    parts.push(h("ul", { class: "notes" }, r.notes.map((n) => h("li", { text: n }))));
  }

  if (r.alternatives.length) {
    parts.push(h("h3", { text: "Что можно посмотреть вместо этого" }));
    parts.push(h("ul", { class: "alts" }, r.alternatives.map((a) =>
      h("li", {}, h("strong", { text: a.name }), h("span", { text: a.note })))));
    parts.push(h("p", { class: "hint", text: "Это примеры из демонстрационного каталога, а не реальные товары." }));
  }

  parts.push(buildFeedback(r));
  parts.push(h("p", { class: "disclaimer", text: r.disclaimer }));

  el.result.replaceChildren(...parts);
  el.result.classList.remove("animate");
  void el.result.offsetWidth; // перезапуск анимации подсветки
  el.result.classList.add("animate");
  renderDetail();
  verdict.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
}

function buildLabel(r) {
  const main = r.items.filter((i) => !i.may_contain);
  const extra = r.items.filter((i) => i.may_contain);
  let flaggedIndex = 0;

  const tokenFor = (item) => {
    const cls = ["tok", `st-${item.status}`];
    if (item.severity) cls.push(`sev-${item.severity}`);
    const t = h("button", {
      type: "button", class: cls.join(" "), "data-pos": item.position,
      "aria-pressed": "false", text: item.raw,
      onclick: () => selectItem(item.position, false),
    });
    if (item.severity) t.style.setProperty("--i", String(flaggedIndex++));
    if (item.severity) t.setAttribute("aria-label", `${item.raw}: ${SEV_LABEL[item.severity]}`);
    return t;
  };

  const join = (items) => items.flatMap((it, i) => (i ? [h("span", { class: "sep", text: ", " }), tokenFor(it)] : [tokenFor(it)]));

  const p = h("p", { class: "label" }, join(main));
  if (extra.length) {
    p.append(h("span", { class: "divider", text: "Может содержать:" }), ...join(extra));
  }
  return p;
}

function selectItem(pos, scroll) {
  selectedPos = pos;
  renderDetail();
  if (scroll) $("detail")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function renderDetail() {
  const box = $("detail");
  if (!box || !lastResult) return;
  document.querySelectorAll(".tok").forEach((t) => t.setAttribute("aria-pressed", String(Number(t.dataset.pos) === selectedPos)));
  const item = lastResult.items.find((i) => i.position === selectedPos);
  if (!item) { box.replaceChildren(); return; }

  const flags = flagsFor(item);
  const title = item.inci || item.raw;
  const sub = [item.ru_name, item.category ? CATEGORY_RU[item.category] || item.category : null].filter(Boolean).join(", ");
  const kids = [h("h4", { text: title })];
  if (sub) kids.push(h("p", { class: "sub", text: sub }));

  if (item.description) kids.push(h("p", { text: item.description }));
  if (item.status === "tentative") {
    kids.push(h("p", { text: `Похоже на «${item.suggestion}», но название распознано неуверенно. Сверьте его с упаковкой: по этому пункту проверка не засчитана.` }));
  } else if (item.status === "unrecognized") {
    kids.push(h("p", { text: "Этого ингредиента нет в базе, поэтому проверка по нему не выполнялась." }));
  } else if (item.status === "colorant") {
    kids.push(h("p", { text: "Краситель по международному индексу Colour Index. В базе нет данных о рисках для красителей." }));
  } else if (item.status === "corrected") {
    kids.push(h("p", { class: "src", text: `На этикетке написано «${item.raw}». Мы исправили это на «${item.inci}»: проверьте, что распознали верно.` }));
  }

  for (const f of flags) {
    const aiLine = lastResult.explanation?.source === "llm" ? lastResult.explanation.per_flag[f.name] : null;
    kids.push(h("p", {}, h("span", { class: `badge sev-${f.severity}`, text: SEV_LABEL[f.severity] }),
      aiLine || f.reasons[0]));
    if (f.reasons.length > (aiLine ? 0 : 1)) {
      kids.push(h("ul", {}, (aiLine ? f.reasons : f.reasons.slice(1)).map((x) => h("li", { text: x }))));
    }
    kids.push(h("p", { class: "src", text: "Основание: " + f.sources.join("; ") }));
  }
  if (!flags.length && item.status !== "unrecognized" && item.status !== "tentative") {
    kids.push(h("p", { class: "src", text: "По вашему профилю замечаний к этому ингредиенту нет." }));
  }
  box.replaceChildren(h("div", { class: "detail" }, kids));
}

/* ---------- обратная связь ---------- */

function buildFeedback(r) {
  const wrap = h("section", { class: "feedback" });
  const render = (state) => {
    if (state === "done") {
      wrap.replaceChildren(h("p", { class: "thanks", text: "Отзыв отправлен. Спасибо!" }));
      return;
    }
    const heading = h("h3", { text: "Результат помог?" });
    const yes = h("button", { type: "button", class: "btn-quiet", text: "Да, помог", onclick: () => submit({ helpful: true }) });
    const no = h("button", { type: "button", class: "btn-quiet", text: "Нет", onclick: () => render("issue") });
    const kids = [heading, h("div", { class: "chips" }, yes, no)];
    if (state === "issue") {
      const sel = h("select", { id: "fbIssue", "aria-label": "Что не так" },
        h("option", { value: "missed_risk", text: "Пропущен важный компонент" }),
        h("option", { value: "false_alarm", text: "Лишнее предупреждение" }),
        h("option", { value: "wrong_recognition", text: "Состав распознан неверно" }),
        h("option", { value: "other", text: "Другое" }));
      const comment = h("textarea", { id: "fbComment", rows: "2", maxlength: "1000", placeholder: "Что именно не так? (необязательно)", "aria-label": "Комментарий" });
      kids.push(h("div", { class: "issue-form" }, sel, comment,
        h("div", {}, h("button", { type: "button", class: "btn-primary", text: "Отправить отзыв",
          onclick: () => submit({ helpful: false, issue: sel.value, comment: comment.value.trim() || null }) }))));
    }
    wrap.replaceChildren(...kids);
  };
  const submit = async (payload) => {
    try {
      await backend.feedback({ scan_id: r.scan_id, ...payload });
      render("done");
    } catch (e) {
      wrap.append(h("p", { class: "error", role: "alert", text: e instanceof TypeError ? "Не удалось отправить отзыв: нет связи с сервером." : e.message }));
    }
  };
  render("ask");
  return wrap;
}

/* ---------- события ---------- */

el.form.addEventListener("submit", (e) => { e.preventDefault(); analyzeText(); });
el.photoBtn.addEventListener("click", () => el.photoInput.click());
el.photoInput.addEventListener("change", () => {
  const f = el.photoInput.files && el.photoInput.files[0];
  el.photoInput.value = "";
  if (!f) return;
  if (f.size > 8 * 1024 * 1024) { showError("Файл больше 8 МБ. Сожмите фото или сделайте снимок поменьше."); return; }
  analyzeImage(f);
});
el.example.addEventListener("click", () => { el.text.value = EXAMPLE; el.text.focus(); showError(""); });
el.addAllergen.addEventListener("click", addAllergen);
el.allergenInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); addAllergen(); }
});
el.allergenInput.addEventListener("blur", () => { if (el.allergenInput.value.trim().length >= 2) addAllergen(); });
document.querySelector(".profile").addEventListener("change", saveProfile);

/* ---------- вопросы по справочнику ---------- */

async function askReference(e) {
  e.preventDefault();
  const input = $("askInput");
  const q = input.value.trim();
  const out = $("askResult");
  if (q.length < 3) { out.replaceChildren(h("p", { class: "hint" }, "Напишите вопрос подлиннее, хотя бы 3 символа.")); return; }
  $("askBtn").disabled = true;
  out.replaceChildren(h("p", { class: "skeleton" }, "Ищем в справочнике…"));
  try {
    const d = await backend.ask(q);
    out.replaceChildren(
      h("p", { class: d.answered ? "ask-answer" : "ask-none", text: d.answer }),
      d.sources.length
        ? h("details", { class: "ask-sources" },
            h("summary", { text: "Откуда ответ: " + d.sources.map((x) => x.title).join(", ") }),
            h("ul", {}, d.sources.map((x) => h("li", { text: x.text }))))
        : null,
      d.answered ? h("p", { class: "hint", text: d.source === "llm"
        ? "Ответ пересказан по найденным фрагментам справочника. Справочная информация, не медицинская рекомендация."
        : "Показан найденный фрагмент справочника. Справочная информация, не медицинская рекомендация." }) : null,
    );
  } catch (err) {
    out.replaceChildren(h("p", { class: "error", text: err instanceof TypeError ? "Нет связи с сервером." : err.message }));
  } finally {
    $("askBtn").disabled = false;
  }
}
$("askForm").addEventListener("submit", askReference);

/* ---------- старт ---------- */

(function init() {
  const had = loadProfile();
  renderAllergens();
  saveProfile();
  const narrow = window.matchMedia("(max-width: 860px)").matches;
  if (narrow && had) el.profileBox.open = false;
  // На широком экране панель профиля всегда открыта: сворачивается только на телефоне.
  el.profileBox.querySelector("summary").addEventListener("click", (e) => {
    if (!window.matchMedia("(max-width: 860px)").matches) e.preventDefault();
  });
  backend.health().then((h0) => {
    el.privacy.textContent = h0.static
      ? "Всё считается прямо в вашем браузере: текст состава, фото и профиль никуда не отправляются."
      : h0.stores_inputs
        ? "Профиль сохраняется в этом браузере. Сервер сохраняет текст состава и профиль для анализа качества."
        : "Профиль сохраняется только в этом браузере. Сервер не хранит ваш текст состава и профиль.";
  }).catch(() => { /* оставляем текст по умолчанию */ });
})();
