/* Браузерная версия: те же правила на Python (Pyodide) + распознавание фото (Tesseract.js).
   Подключается только в статической сборке; интерфейс обращается к window.staticBackend. */
"use strict";
(function () {
  const worker = new Worker("pyodide-worker.js", { type: "module" });
  const pending = new Map();
  let nextId = 1;
  worker.onmessage = (ev) => {
    const { id, ok, result, error } = ev.data;
    const p = pending.get(id);
    if (!p) return;
    pending.delete(id);
    ok ? p.resolve(result) : p.reject(new Error("Не удалось запустить расчёт в браузере: " + error));
  };
  worker.onerror = (ev) => {
    for (const p of pending.values()) p.reject(new Error("Не удалось запустить расчёт в браузере. Обновите страницу."));
    pending.clear();
    ev.preventDefault();
  };
  function call(type, payload) {
    return new Promise((resolve, reject) => {
      const id = nextId++;
      pending.set(id, { resolve, reject });
      worker.postMessage({ id, type, payload });
    });
  }
  call("init").catch(() => { /* ошибку покажет первый запрос */ });   // греем движок сразу при открытии страницы

  function parse(json) {
    const d = JSON.parse(json);
    if (d.error) throw new Error(d.error);
    return d;
  }

  /* ---------- распознавание фото ---------- */

  const MAX_IMAGE_BYTES = 8 * 1024 * 1024;
  let tessWorker = null;

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src; s.onload = resolve; s.onerror = () => reject(new Error("Не удалось загрузить модуль распознавания фото."));
      document.head.append(s);
    });
  }

  async function getTesseract() {
    if (tessWorker) return tessWorker;
    if (!window.Tesseract) await loadScript("vendor/tesseract/tesseract.min.js");
    const base = new URL("vendor/tesseract/", location.href).href;
    tessWorker = await Tesseract.createWorker(["rus", "eng"], 1, {
      workerPath: base + "worker.min.js", corePath: base, langPath: base + "lang", gzip: true,
    });
    await tessWorker.setParameters({ tessedit_pageseg_mode: "6" });   // единый блок текста, как на сервере
    return tessWorker;
  }

  /* Серое изображение, растяжение контраста, увеличение мелкого шрифта (как app/ocr.py). */
  async function prepare(file) {
    let bmp;
    try {
      bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
    } catch (_) {
      throw new Error("Не удалось прочитать файл как изображение (нужен JPEG, PNG или WebP).");
    }
    let w = bmp.width, h = bmp.height;
    if (w * h > 40_000_000) throw new Error("Изображение слишком большое по размеру в пикселях.");
    let scale = 1;
    if (w < 1600) scale = Math.min(3, 1600 / w);
    else if (w > 3200) scale = 3200 / w;
    w = Math.round(w * scale); h = Math.round(h * scale);
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(bmp, 0, 0, w, h);
    const img = ctx.getImageData(0, 0, w, h);
    const d = img.data, n = w * h, hist = new Uint32Array(256), gray = new Uint8Array(n);
    for (let i = 0; i < n; i++) {
      const g = Math.round(0.299 * d[4 * i] + 0.587 * d[4 * i + 1] + 0.114 * d[4 * i + 2]);
      gray[i] = g; hist[g]++;
    }
    const cut = n * 0.01;
    let lo = 0, hi = 255, acc = 0;
    for (let v = 0; v < 256; v++) { acc += hist[v]; if (acc > cut) { lo = v; break; } }
    acc = 0;
    for (let v = 255; v >= 0; v--) { acc += hist[v]; if (acc > cut) { hi = v; break; } }
    const span = Math.max(1, hi - lo);
    for (let i = 0; i < n; i++) {
      const v = Math.max(0, Math.min(255, Math.round(((gray[i] - lo) * 255) / span)));
      d[4 * i] = d[4 * i + 1] = d[4 * i + 2] = v; d[4 * i + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    return canvas;
  }

  function meanConfidence(data) {
    const words = [];
    const walk = (blocks) => (blocks || []).forEach((b) => (b.paragraphs || []).forEach((p) =>
      (p.lines || []).forEach((l) => (l.words || []).forEach((w) => words.push(w)))));
    walk(data.blocks);
    const good = words.filter((w) => (w.text || "").trim() && w.confidence >= 0);
    if (!good.length) return typeof data.confidence === "number" ? data.confidence : 0;
    const total = good.reduce((s, w) => s + w.text.trim().length, 0);
    return good.reduce((s, w) => s + w.confidence * w.text.trim().length, 0) / total;
  }

  window.staticBackend = {
    async analyze(payload) {
      return parse(await call("analyze", payload));
    },
    async analyzeImage(file, profile, common) {
      if (file.size > MAX_IMAGE_BYTES) throw new Error("Файл больше 8 МБ.");
      const canvas = await prepare(file);
      let data;
      try {
        const t = await getTesseract();
        data = (await t.recognize(canvas, {}, { blocks: true })).data;
      } catch (e) {
        throw new Error("Не удалось распознать текст на фото. Введите состав текстом.");
      }
      const text = (data.text || "").trim();
      if (!text) throw new Error("На фото не найден текст. Снимите состав крупнее и при хорошем освещении.");
      const conf = Math.round(meanConfidence(data) * 10) / 10;
      return parse(await call("analyze", { text, profile, ...common, ocr_confidence: conf, extracted_text: text }));
    },
    async ask(question) {
      return parse(await call("ask", question));
    },
    async feedback() { return { status: "saved" }; },
    async health() { return { stores_inputs: false, static: true }; },
  };
})();
