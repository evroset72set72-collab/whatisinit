/* Фоновый поток (module worker): запускает Python (Pyodide) и считает разбор состава на устройстве. */
import { loadPyodide } from "./vendor/pyodide/pyodide.mjs";

let api = null;
const ready = (async () => {
  const base = new URL("vendor/pyodide/", self.location.href).href;
  const py = await loadPyodide({ indexURL: base });
  const manifest = await (await fetch("py/manifest.json")).json();
  const dirs = new Set();
  for (const f of manifest.files) {
    const res = await fetch("py/" + ((manifest.rename || {})[f] || f));
    if (!res.ok) throw new Error("Не удалось загрузить " + f);
    const path = "/work/" + f;
    const dir = path.slice(0, path.lastIndexOf("/"));
    if (!dirs.has(dir)) { py.FS.mkdirTree(dir); dirs.add(dir); }
    py.FS.writeFile(path, new Uint8Array(await res.arrayBuffer()));
  }
  py.runPython("import sys\nsys.path.insert(0, '/work')");
  api = py.pyimport("app.static_api");
  api.warm_up();
  return true;
})();

self.onmessage = async (ev) => {
  const { id, type, payload } = ev.data;
  try {
    await ready;
    let out;
    if (type === "init") out = "ok";
    else if (type === "analyze") out = api.analyze(JSON.stringify(payload));
    else if (type === "ask") out = api.ask(payload);
    else throw new Error("unknown message " + type);
    self.postMessage({ id, ok: true, result: out });
  } catch (e) {
    self.postMessage({ id, ok: false, error: String(e && e.message || e) });
  }
};
