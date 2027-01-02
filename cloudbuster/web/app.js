// Oberfläche ohne Baukasten. Alles aus Funk und Netz landet über textContent im Dokument, nie als HTML.
const $ = (id) => document.getElementById(id);
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "value" || k === "checked" || k === "disabled") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(9).filter((x) => x !== null && x !== undefined && x !== false && x !== ""));
  if (tag === "select" && props.value !== undefined) el.value = props.value;
  return el;
}
const btn = (label, onclick, props = {}) => h("button", { type: "button", onclick, ...props }, label);
const card = (...x) => h("section", { class: "card" }, ...x);
const row = (...x) => h("div", { class: "row" }, ...x);
const split = (...x) => h("div", { class: "row split" }, ...x);
const small = (...x) => h("small", {}, ...x);
const tag = (t, kind = "") => h("span", { class: "tag " + kind }, t);

let s = null, view = "devices", wiz = null, edit = null, chart = null, busy = "", shown = "", found = null, espForm = { address: "", key: "" }, accForm = { email: "", password: "" };
const CLOUDS = { acinfinity: "AC Infinity", vivosun: "Vivosun" };
const DAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];

function note(t) { $("note").textContent = t; $("note").hidden = !t; }
async function cmd(kind, body = {}) {
  note("");
  try {
    const r = await fetch("/api/command", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind, ...body }) }), v = await r.json();
    if (r.status === 401) return location.assign("/login");
    if (!r.ok) throw Error(v.error);
    return v.result ?? true;
  } catch (e) { note(e instanceof TypeError ? "Das Programm antwortet nicht. Läuft es noch?" : e.message); return null; }
}
async function work(label, job) { busy = label; draw(true); try { return await job(); } finally { busy = ""; draw(true); } }

// ── Werte ─────────────────────────────────────────────────────
const fmt = (key, v) => { const m = s.metrics[key.split("/").pop()]; return v === null || v === undefined ? "–" : m ? v.toLocaleString("de-DE", { minimumFractionDigits: m[2], maximumFractionDigits: m[2] }) + " " + m[1] : String(v); };
const allOutputs = () => s.devices.flatMap((d) => Object.entries(d.outputs).map(([k, o]) => ({ key: d.id + "/" + k, label: d.name + ": " + o.name, ...o })));
const allSensors = () => s.devices.flatMap((d) => Object.keys(d.sensors).map((k) => ({ key: d.id + "/" + k, label: d.name + ": " + s.metrics[k][0], unit: s.metrics[k][1] })));
const nameOf = (key) => [...allOutputs(), ...allSensors()].find((x) => x.key === key)?.label ?? "Gerät nicht erreichbar";
const statusTag = (d) => tag(d.status, d.status === "verbunden" ? "ok" : d.status === "getrennt" || d.status === "veraltet" ? "bad" : "warn");

// ── Geräte ────────────────────────────────────────────────────
async function switchTo(d, key, o, value) {
  const what = o.kind === "switch" ? `${o.name} ${value ? "ein" : "aus"}schalten?` : `${o.name} auf ${value}${o.max === 100 ? " %" : " von " + o.max} stellen?`;
  if (!confirm(o.mode ? `${o.name} läuft gerade nach „${o.mode}“. Trotzdem von Hand übernehmen? Die Automatik des Geräts ist danach für diesen Ausgang aus.` : what)) return draw(true);
  await cmd("set", { target: d.id + "/" + key, value, force: !!o.mode });
  draw(true);
}
function output(d, [key, o]) {
  const strip = d.driver === "ggs", unavailable = !d.writes || o.value === null || o.busy;
  const lock = unavailable || (strip && !!o.mode), id = "o-" + d.id + key;
  const state = o.busy ? "schaltet …" : o.value === null ? "–" : o.kind === "switch" ? (o.value ? "an" : "aus") : o.max === 100 ? o.value + " %" : `${o.value} von ${o.max}`;
  const val = h("span", {}, state);
  const takeover = async () => {
    const question = o.saved ? "Gespeicherte Automatik an die Leiste zurückgeben? Der Zeitplan kann sofort schalten."
      : "Automatik der Leiste sichern und den aktuellen Zustand beibehalten? Danach können aktive Cloudbuster-Regeln schalten.";
    if (confirm(d.name + " · " + o.name + "\n" + question)) await cmd("takeover", { target: d.id + "/" + key, back: !!o.saved });
  };
  return h("div", { class: "out" }, h("span", { class: "name" }, o.name, " ", o.mode && tag(o.mode, "warn")), val,
    o.kind === "switch" ? h("button", { id, type: "button", role: "switch", class: "switch", "aria-checked": o.value === null ? "mixed" : String(!!o.value), "aria-label": o.name, disabled: lock, onclick: () => switchTo(d, key, o, o.value ? 0 : 1) })
      : h("input", { id, type: "range", min: 0, max: o.max, value: o.value ?? 0, disabled: lock, "aria-label": o.name, oninput: (e) => (val.textContent = e.target.value + (o.max === 100 ? " %" : " von " + o.max)), onchange: (e) => { e.target.blur(); switchTo(d, key, o, +e.target.value); } }),
    strip && (o.mode || o.saved) && btn(o.saved ? "An Leiste zurückgeben" : "Übernehmen", takeover, { disabled: unavailable, "aria-label": o.name + (o.saved ? " an Leiste zurückgeben" : " übernehmen") }));
}
function deviceCard(d) {
  const outs = Object.entries(d.outputs);
  return card(split(h("h2", {}, d.name), statusTag(d)), small(d.brand, " · ", d.model, d.driver.endsWith("_account") ? " · über die Cloud" : "", d.driver === "demo" ? " · alle Werte erfunden" : ""),
    d.switch_hint && !d.error && small(d.switch_hint),
    d.error && d.status !== "verbunden" && h("p", { class: "dim" }, d.error),
    h("div", { class: "values" }, Object.entries(d.sensors).map(([k, v]) => h("button", { type: "button", title: "Verlauf zeigen", onclick: () => openChart(d.id + "/" + k) }, small(s.metrics[k][0]), h("b", {}, fmt(k, v))))),
    outs.map((x) => output(d, x)),
    outs.length > 0 && !d.writes && small("Schalten ist gesperrt. Freigeben unter Einstellungen."));
}
function devices() {
  if (!s.devices.length) return [h("h1", {}, "Noch keine Geräte"), btn("Einrichtung starten", () => startWizard(), { class: "primary" })];
  return [split(h("h1", {}, "Geräte"), btn("Gerät hinzufügen", () => startWizard())), h("div", { class: "grid" }, s.devices.map(deviceCard)), chart && chartCard()];
}

// ── Verlauf ───────────────────────────────────────────────────
async function openChart(source, hours = chart?.hours ?? 24) {
  chart = { source, hours, data: null }; draw(true);
  const r = await fetch(`/api/history?source=${encodeURIComponent(source)}&hours=${hours}`);
  if (r.ok && chart?.source === source) { chart.data = await r.json(); draw(true); $("chart")?.scrollIntoView({ block: "nearest" }); }
}
function svg(tagName, a, ...k) { const e = document.createElementNS("http://www.w3.org/2000/svg", tagName); for (const [n, v] of Object.entries(a)) e.setAttribute(n, v); e.append(...k); return e; }
function chartCard() {
  const c = chart, key = c.source.split("/").pop(), W = 900, H = 240, L = 58, B = 26;
  const head = split(h("h2", { id: "chart" }, nameOf(c.source)), row([[6, "6 Std."], [24, "24 Std."], [168, "7 Tage"], [720, "30 Tage"]].map(([n, t]) => btn(t, () => openChart(c.source, n), { class: c.hours === n ? "sel" : "", "aria-pressed": String(c.hours === n) })), btn("Schließen", () => { chart = null; draw(true); }, { class: "quiet" })));
  if (!c.data) return card(head, small("Wird geladen …"));
  if (c.data.length < 2) return card(head, small("Noch zu wenig Daten. Jede Minute kommt ein Wert dazu."));
  const t1 = Date.now(), t0 = t1 - c.hours * 36e5, lo0 = Math.min(...c.data.map((d) => d[2])), hi0 = Math.max(...c.data.map((d) => d[3])), pad = (hi0 - lo0) * 0.1 || Math.abs(hi0) * 0.05 || 1, lo = lo0 - pad, hi = hi0 + pad;
  const x = (t) => L + ((t - t0) / (t1 - t0)) * (W - L - 8), y = (v) => 8 + (1 - (v - lo) / (hi - lo)) * (H - B - 8), gap = Math.max(180e3, c.hours * 6e3 * 3);
  const path = c.data.map((d, i) => (i && d[0] - c.data[i - 1][0] < gap ? "L" : "M") + x(d[0]).toFixed(1) + " " + y(d[1]).toFixed(1)).join("");
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `${nameOf(c.source)}, kleinster Wert ${fmt(key, lo0)}, größter ${fmt(key, hi0)}` });
  for (let i = 0; i < 4; i++) { const v = lo + ((hi - lo) * (i + 0.5)) / 4; g.append(svg("line", { x1: L, x2: W - 8, y1: y(v), y2: y(v), stroke: "#262626" }), svg("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, v.toLocaleString("de-DE", { maximumFractionDigits: s.metrics[key]?.[2] ?? 0 }))); }
  for (let i = 0; i <= 4; i++) { const t = t0 + ((t1 - t0) * i) / 4; g.append(svg("text", { x: x(t), y: H - 6, "text-anchor": i ? (i === 4 ? "end" : "middle") : "start" }, new Date(t).toLocaleString("de-DE", c.hours > 24 ? { day: "2-digit", month: "2-digit" } : { hour: "2-digit", minute: "2-digit" }))); }
  const cross = svg("line", { y1: 8, y2: H - B, stroke: "#777", visibility: "hidden" }), tip = h("div", { class: "tip", hidden: true });
  g.append(svg("path", { d: path, fill: "none", stroke: "#dbedb1", "stroke-width": 2, "vector-effect": "non-scaling-stroke" }), cross);
  const box = h("div", { class: "plot", onpointermove: (e) => {
    const r = g.getBoundingClientRect(), t = t0 + (((e.clientX - r.left) / r.width) * W - L) / (W - L - 8) * (t1 - t0), d = c.data.reduce((a, b) => (Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a));
    cross.setAttribute("x1", x(d[0])); cross.setAttribute("x2", x(d[0])); cross.setAttribute("visibility", "visible");
    tip.hidden = false; tip.textContent = `${new Date(d[0]).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}  ${fmt(key, d[1])}`;
    tip.style.left = Math.min(r.width - tip.offsetWidth, Math.max(0, (x(d[0]) / W) * r.width + 10)) + "px";
  }, onpointerleave: () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); } }, g, tip);
  return card(head, box, small(`kleinster Wert ${fmt(key, lo0)} · größter Wert ${fmt(key, hi0)}`));
}

// ── Regeln ────────────────────────────────────────────────────
const say = {
  time: (c) => `${c.from} bis ${c.to} Uhr${c.days.length < 7 ? " (" + c.days.map((d) => DAYS[d]).join(", ") + ")" : ""}`,
  sensor: (c) => `${nameOf(c.source)} ${c.op === ">" ? "über" : "unter"} ${fmt(c.source, c.value)}`,
  cycle: (c) => `immer ${c.on} Min. an, ${c.off} Min. aus`,
  output: (c) => `${nameOf(c.target)} ist ${c.on ? "an" : "aus"}`,
};
const sayDo = (a) => a.type === "alarm" ? "Meldung ins Protokoll" : a.type === "switch" ? `${nameOf(a.target)} ${a.on ? "an" : "aus"}` : `${nameOf(a.target)} auf ${a.level}, danach ${a.back}${a.fade ? `, Rampe ${a.fade} Min.` : ""}`;
function rules() {
  if (edit) return [editor()];
  const locked = [...new Set(s.rules.filter((r) => r.do.target).map((r) => r.do.target.split("/")[0]))].map((id) => s.devices.find((d) => d.id === id)).filter((d) => d && !d.writes);
  return [split(h("h1", {}, "Regeln"), btn("Neue Regel", () => { edit = { name: "", match: "all", when: [{ type: "time", from: "06:00", to: "00:00", days: [0, 1, 2, 3, 4, 5, 6] }], do: firstTarget(), else: "reverse", delay: 0, maxOn: 0, pause: 0, fail: "off", enabled: true }; draw(true); }, { class: "primary" })),
    card(split(h("div", { class: "grow" }, h("h2", {}, s.armed ? "Regeln dürfen schalten" : "Probelauf"), small(s.armed ? "Regeln schalten freigegebene Geräte selbst." : "Regeln schreiben nur ins Protokoll, was sie tun würden.")), h("button", { id: "arm", type: "button", role: "switch", class: "switch", "aria-label": "Regeln dürfen schalten", "aria-checked": String(s.armed), onclick: () => (s.armed || confirm("Regeln ab jetzt wirklich schalten lassen?")) && cmd("arm", { on: !s.armed }) })),
      locked.length > 0 && h("p", { class: "dim" }, `Noch gesperrt, Regeln können hier nichts schalten: ${locked.map((d) => d.name).join(", ")}`)),
    s.rules.length ? h("div", { class: "grid" }, s.rules.map((r, i) => {
      const st = s.engine.rules[r.id], t = s.engine.targets[r.do.target];
      return card(split(h("h2", {}, r.name), tag(!r.enabled ? "aus" : st?.active ? "aktiv" : st?.why ?? "…", r.enabled && st?.active ? "ok" : "")),
        h("p", {}, "Wenn ", r.when.map((c) => say[c.type](c)).join(r.match === "all" ? " und " : " oder "), ", dann ", sayDo(r.do), "."), t?.note && t.rule === r.name && small(t.note),
        row(btn("Bearbeiten", () => { edit = structuredClone(r); draw(true); }), btn(r.enabled ? "Ausschalten" : "Einschalten", () => cmd("rule.toggle", { id: r.id })), i > 0 && btn("Nach oben", () => cmd("rule.up", { id: r.id }), { title: "Bei gleichem Ziel gewinnt die obere Regel" }), btn("Löschen", () => confirm(`Regel „${r.name}“ löschen?`) && cmd("rule.delete", { id: r.id }), { class: "quiet" })));
    })) : h("p", { class: "dim" }, "Zum Beispiel: Licht von 6 bis 24 Uhr, oder Abluft an, wenn die Feuchte über 65 % steigt.")];
}
const targetDo = (o) => (o.kind === "switch" ? { type: "switch", target: o.key, on: true } : { type: "dimmer", target: o.key, level: o.max === 100 ? 60 : 6, back: 0, fade: 0 });
const firstTarget = () => { const o = allOutputs()[0]; return o ? targetDo(o) : { type: "alarm" }; };
function editor() {
  const r = edit, set = (f) => (e) => { f(e.target.type === "number" ? +e.target.value : e.target.type === "checkbox" ? e.target.checked : e.target.value); draw(true); };
  const num = (label, v, f, max, min = 0) => h("label", { class: "stack" }, label, h("input", { type: "number", min, max, step: "any", value: v, "aria-label": label, onchange: set(f) }));
  const pick = (label, v, opts, f) => h("select", { value: v, "aria-label": label, onchange: set(f) }, opts.map(([k, t]) => h("option", { value: k }, t)));
  const fresh = { time: () => ({ type: "time", from: "06:00", to: "00:00", days: [0, 1, 2, 3, 4, 5, 6] }), sensor: () => { const x = allSensors()[0], [d, k] = x?.key.split("/") ?? []; return { type: "sensor", source: x?.key ?? "", op: ">", value: Math.ceil(s.devices.find((v) => v.id === d)?.sensors[k] ?? 0) + 2 }; }, cycle: () => ({ type: "cycle", on: 15, off: 45 }), output: () => ({ type: "output", target: allOutputs().find((o) => o.key !== r.do.target)?.key ?? "", on: true }) };
  const cond = (c, i) => h("div", { class: "cond" }, pick("Art", c.type, [["time", "Uhrzeit"], ["sensor", "Messwert"], ["cycle", "Intervall"], ["output", "anderer Ausgang"]], (v) => (r.when[i] = fresh[v]())),
    c.type === "time" && [h("input", { type: "time", value: c.from, "aria-label": "von", onchange: set((v) => (c.from = v)) }), "bis", h("input", { type: "time", value: c.to, "aria-label": "bis", onchange: set((v) => (c.to = v)) }), h("div", { class: "days" }, DAYS.map((d, n) => btn(d, () => { c.days = c.days.includes(n) ? c.days.filter((x) => x !== n) : [...c.days, n].sort(); draw(true); }, { class: c.days.includes(n) ? "sel" : "", "aria-pressed": String(c.days.includes(n)) })))],
    c.type === "sensor" && [pick("Messwert", c.source, allSensors().map((x) => [x.key, x.label]), (v) => (c.source = v)), pick("Vergleich", c.op, [[">", "über"], ["<", "unter"]], (v) => (c.op = v)), h("input", { type: "number", step: "any", value: c.value, "aria-label": "Grenze", onchange: set((v) => (c.value = v)) }), s.metrics[c.source.split("/").pop()]?.[1]],
    c.type === "cycle" && [h("input", { type: "number", min: 1, value: c.on, "aria-label": "Minuten an", onchange: set((v) => (c.on = v)) }), "Min. an,", h("input", { type: "number", min: 1, value: c.off, "aria-label": "Minuten aus", onchange: set((v) => (c.off = v)) }), "Min. aus"],
    c.type === "output" && [pick("Ausgang", c.target, allOutputs().map((x) => [x.key, x.label]), (v) => (c.target = v)), "ist", pick("Zustand", String(c.on), [["true", "an"], ["false", "aus"]], (v) => (c.on = v === "true"))],
    r.when.length > 1 && btn("Entfernen", () => { r.when.splice(i, 1); draw(true); }, { class: "quiet" }));
  const o = allOutputs().find((x) => x.key === r.do.target);
  return card(h("h1", {}, r.id ? "Regel bearbeiten" : "Neue Regel"), h("label", { class: "stack" }, "Name", h("input", { value: r.name, maxlength: 40, onchange: set((v) => (r.name = v)) })),
    h("h2", {}, "Wenn"), r.when.length > 1 && pick("Verknüpfung", r.match, [["all", "alles davon zutrifft"], ["any", "eines davon zutrifft"]], (v) => (r.match = v)), r.when.map(cond), r.when.length < 6 && row(btn("Bedingung dazu", () => { r.when.push(allSensors().length ? fresh.sensor() : fresh.cycle()); draw(true); })),
    h("h2", {}, "Dann"), row(pick("Ziel", r.do.target ?? "alarm", [...allOutputs().map((x) => [x.key, x.label]), ["alarm", "nur Meldung ins Protokoll"]], (v) => (r.do = v === "alarm" ? { type: "alarm" } : targetDo(allOutputs().find((x) => x.key === v)))), r.do.type === "switch" && pick("Schalten", String(r.do.on), [["true", "einschalten"], ["false", "ausschalten"]], (v) => (r.do.on = v === "true"))),
    r.do.type === "dimmer" && row(num(`Stufe (0 bis ${o?.max ?? 100})`, r.do.level, (v) => (r.do.level = v), o?.max), num("danach", r.do.back, (v) => (r.do.back = v), o?.max), num("Rampe in Minuten", r.do.fade, (v) => (r.do.fade = v), 180)),
    h("details", {}, h("summary", {}, "Feineinstellung"), h("div", { class: "row", style: "margin-top:12px" }, num("Muss so lange zutreffen (Sekunden)", r.delay, (v) => (r.delay = v), 3600), num("Höchstlaufzeit (Minuten, 0 = ohne)", r.maxOn, (v) => (r.maxOn = v), 1440), num("Pause danach (Minuten)", r.pause, (v) => (r.pause = v), 1440),
      h("label", { class: "stack" }, "Wenn nicht mehr erfüllt", pick("Danach", r.else, [["reverse", "zurückstellen"], ["keep", "so lassen"]], (v) => (r.else = v))), h("label", { class: "stack" }, "Wenn der Messwert fehlt", pick("Ohne Messwert", r.fail, [["off", "gilt als nicht erfüllt"], ["on", "gilt als erfüllt"], ["keep", "Zustand behalten"]], (v) => (r.fail = v))))),
    row(btn("Speichern", async () => { if (await cmd("rule.save", { rule: edit })) { edit = null; draw(true); } }, { class: "primary" }), btn("Abbrechen", () => { edit = null; note(""); draw(true); })));
}

// ── Einstellungen ─────────────────────────────────────────────
let updateResult, selectedBackup;
const localHost = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
const remaining = seconds => [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map(n => String(n).padStart(2, "0")).join(":");
function exportReport() {
  const report = {
    version: s.version, radio: s.radio.mode, proxies: s.radio.online, radioError: !!s.radio.error,
    accounts: s.accounts.map(a => ({ brand: a.brand, ready: a.ready, error: !!a.error, live: a.live, liveError: !!a.live_error,
      calls: a.calls, http: a.http, pause: a.pause })),
    devices: s.devices.map(d => ({ driver: d.driver, status: ["verbunden", "getrennt", "sucht", "veraltet"].includes(d.status) ? d.status : "unbekannt", sensors: Object.keys(d.sensors).length,
      outputs: Object.keys(d.outputs).length, age: d.age, error: !!d.error, switchingIssue: !!d.switch_hint })),
  };
  const link = h("a", { download: "cloudbuster-diagnose.json", href: URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" })) });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
function diagnosis() {
  const online = s.devices.filter(d => d.status === "verbunden").length;
  return [split(h("h1", {}, "Diagnose"), btn("Bericht speichern", exportReport)),
    small("Der JSON-Bericht enthält Verbindungsdaten und Zähler ohne Namen, Adressen, Protokolltexte oder Zugangsdaten."),
    h("div", { class: "grid" }, card(split(h("h2", {}, "Geräte"), tag(online + " / " + s.devices.length + " verbunden", online === s.devices.length ? "ok" : "warn")),
      s.devices.map(d => h("div", {}, split(h("b", {}, d.name), statusTag(d)),
        small(d.error || d.switch_hint || Object.keys(d.sensors).length + " Messwerte · " + Object.keys(d.outputs).length + " Ausgänge"))),
      !s.devices.length && small("Noch keine Geräte eingerichtet.")),
      card(h("h2", {}, "Bluetooth"), small(({off:"Ausgeschaltet", pc:"Am Rechner", esp:s.radio.online + " ESP32 online"})[s.radio.mode]), s.radio.error && h("p", {}, s.radio.error)),
      s.accounts.map(a => card(split(h("h2", {}, a.title), tag(a.error ? "Fehler" : a.ready ? "bereit" : "wartet", a.error ? "bad" : a.ready ? "ok" : "warn")),
        small(a.name), a.error && h("p", {}, a.error), a.brand === "vivosun" && [
          split("Sitzung", a.session_saved ? "gespeichert" : "fehlt"),
          split("MQTT", a.live ? "verbunden" : a.live_error ? "getrennt" : "wartet"),
          a.live_error && a.live_error !== a.error && small(a.live_error),
          split("HTTP · letzte 60 min", String(a.calls)), small("Seit Verbindungsstart, inklusive AWS."),
          a.http && small(a.http.path + " · " + (a.http.status ?? "ohne Antwort")),
          a.pause > 0 && split("Sperrzeit", tag(remaining(a.pause), "bad"))]))),
    card(split(h("h2", {}, "Cloudbuster " + s.version), localHost && btn(busy || "Auf GitHub prüfen", () => work("Prüfe …", async () => { updateResult = await cmd("update"); }), { disabled: !!busy })),
      updateResult ? row("Version auf main: " + updateResult.version, updateResult.new ? h("a", { href: "https://github.com/ottco-dev/grower-cloudbuster", target: "_blank", rel: "noopener" }, "Update ansehen") : "Keine neuere Version") : small("Prüfung nur auf Klick am Host. Es wird nichts installiert."))];
}
function maintenance() {
  if (!localHost) return small("Sicherungen und Discord direkt am Host über localhost einrichten.");
  const save = e => {
    e.preventDefault();
    const url = new FormData(e.target).get("url");
    if (confirm("Bei jedem Regelalarm den Regelnamen an diesen Discord-Kanal senden? Das gilt auch im Probelauf. Die Webhook-URL wird unverschlüsselt in config.json gespeichert.")) {
      work("Speichere …", () => cmd("discord", { url }));
    }
  };
  return h("div", { class: "grid" },
    card(h("h2", {}, "Sicherungen"), small("Die letzten zehn Stände von Regeln und Namen. Änderungen werden automatisch gesichert. Zum Wiederherstellen müssen dieselben Geräte eingerichtet und die Regeln im Probelauf sein."),
      row(btn("Jetzt sichern", () => cmd("backup")), small(s.backups.length + " / 10")),
      s.backups.length > 0 && row(h("select", { id: "backup-file", "aria-label": "Sicherung", value: s.backups.includes(selectedBackup) ? selectedBackup : s.backups[0], onchange: e => selectedBackup = e.target.value },
        s.backups.map(file => h("option", { value: file }, new Date(Number(file.slice(9,-5)) / 1e6).toLocaleString("de-DE")))),
        btn("Wiederherstellen", () => confirm("Regeln und Namen mit der Sicherung ersetzen?") && cmd("restore", { file: $("backup-file").value }), { disabled: s.armed }))),
    card(split(h("h2", {}, "Discord"), tag(s.discord ? "aktiv" : "aus", s.discord ? "ok" : "")),
      small("Nur Regelalarme mit Regelnamen. Auch im Probelauf."),
      s.discord ? btn("Webhook entfernen", () => confirm("Discord-Alarme beenden und Webhook lokal löschen?") && cmd("discord", { remove: true }))
        : h("form", { class: "stack", onsubmit: save }, h("label", { class: "stack" }, "Webhook-URL", h("input", { type: "password", required: true, name: "url", autocomplete: "off", placeholder: "https://discord.com/api/webhooks/…" })), row(h("button", { disabled: !!busy }, "Alarme aktivieren")))));
}

let tail = null;
function tailscaleCard() {
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  const run = (action) => work("Prüfe Tailscale …", async () => {
    tail = await cmd("tailscale", { action });
  });
  return card(h("h2", {}, "Tailscale"),
    small("Privater HTTPS-Zugriff über den Cloudbuster-Rechner. Tailscale muss dort installiert und verbunden sein."),
    local ? row(btn(busy || "Status prüfen", () => run("status"), { disabled: !!busy }),
      tail && (tail.active ? [h("a", { href: tail.url, target: "_blank", rel: "noopener" }, tail.url),
        btn("Freigabe beenden", () => confirm("Cloudbuster auf Port 9443 im Tailnet abschalten?") && run("disable"), { disabled: !!busy })]
        : btn("Im Tailnet freigeben", () => confirm("Dashboard dauerhaft per Tailscale Serve auf HTTPS-Port 9443 freigeben? Erlaubte Tailnet-Geräte können sich mit dem Zugangscode aus dem Terminal anmelden. Die Freigabe bleibt nach Programmende bestehen.") && run("enable"), { disabled: !!busy, class: "primary" })))
    : small("Zum Einrichten am Host über localhost öffnen. Auf einem Pi ist auch ein SSH-Tunnel möglich."));
}
function settings() {
  const rad = s.radio;
  const rename = async (id, old, out) => { const n = prompt("Neuer Name", old); if (n && n !== old) await cmd("rename", { id, name: n, output: out }); };
  return [h("h1", {}, "Einstellungen"), maintenance(), tailscaleCard(),
    h("div", { class: "grid" }, s.devices.map((d) => card(split(h("h2", {}, d.name), statusTag(d)), small(`${d.brand} · ${d.model}`), small("Stand: " + d.proof),
      Object.keys(d.outputs).length > 0 && split(h("div", { class: "grow" }, "Schalten freigeben", h("br"), small("Für Handbedienung und Regeln")), h("button", { id: "w-" + d.id, type: "button", role: "switch", class: "switch", "aria-label": `Schalten freigeben für ${d.name}`, "aria-checked": String(d.writes), onclick: () => (d.writes || confirm(`${d.name}: Schalten freigeben?`)) && cmd("writes", { id: d.id, on: !d.writes }) })),
      Object.keys(d.outputs).length > 0 && h("details", {}, h("summary", {}, "Ausgänge benennen"), h("div", { class: "list" }, Object.entries(d.outputs).map(([k, o]) => split(o.name, btn("Umbenennen", () => rename(d.id, o.name, k), { class: "quiet" }))))),
      row(btn("Umbenennen", () => rename(d.id, d.name)), btn("Entfernen", () => confirm(`${d.name} entfernen? Der Verlauf bleibt gespeichert.`) && cmd("remove", { id: d.id }), { class: "quiet" }))))),
    card(split(h("h2", {}, "Verbindung"), tag(rad.error ? "Problem" : { off: "aus", pc: "Bluetooth am PC", esp: `${rad.online} von ${rad.proxies.length} ESP32 online` }[rad.mode], rad.error ? "bad" : rad.mode === "off" ? "" : "ok")), rad.error && h("p", {}, rad.error),
      rad.mode === "esp" && h("div", { class: "list" }, rad.proxies.map((p) => split(`${p.name} (${p.address})`, btn("Entfernen", () => confirm("Diesen ESP32 entfernen?") && cmd("radio.forget", { address: p.address }), { class: "quiet" })))), row(btn("Verbindung ändern", () => startWizard(0)))),
    s.accounts.map((a) => card(split(h("h2", {}, a.title + ", Konto"), tag(a.error ? "Problem" : a.ready ? "verbunden" : "meldet sich an", a.error ? "bad" : a.ready ? "ok" : "warn")), small(a.name + " · über die Cloud des Herstellers"), a.error && h("p", {}, a.error),
      row(a.pause > 0 ? tag("Pause " + remaining(a.pause), "warn") : btn(a.error ? "Neu anmelden" : "Gerät hinzufügen", () => { startWizard(a.error ? 1 : 2, "account"); wiz.brand = a.brand; draw(true); }), btn("Konto entfernen", () => confirm("Konto entfernen? Die Zugangsdaten und die Geräte aus diesem Konto werden hier gelöscht.") && cmd("account.remove", { id: a.id }), { class: "quiet" })))),
    card(h("h2", {}, "Protokoll"), h("div", { class: "list" }, s.events.length ? s.events.slice(0, 40).map((e) => h("div", {}, small(new Date(e.t).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }), "  "), e.kind === "error" || e.kind === "alarm" ? tag(e.kind === "error" ? "Fehler" : "Alarm", "bad") : "", " ", e.msg)) : small("Noch nichts passiert.")))];
}

// ── Einrichtung ───────────────────────────────────────────────
const STEPS = ["Weg", "Verbinden", "Geräte", "Freigeben"];
function startWizard(step = 0, way = s.radio.mode === "off" ? null : s.radio.mode) { wiz = { step, way }; accForm = { email: "", password: "" }; edit = null; note(""); draw(true); }
function wizard() {
  const body = [wayStep, { esp: espStep, pi: piStep, account: accountStep, lan: lanStep }[wiz.way] ?? pcStep, wiz.way === "account" ? accountDevices : wiz.way === "lan" ? lanDevice : deviceStep, freeStep][wiz.step]();
  return [h("ol", { class: "steps" }, STEPS.map((t, i) => h("li", { "aria-current": i === wiz.step ? "step" : null }, `${i + 1} ${t}`))), ...body,
    row(wiz.step > 0 && btn("Zurück", () => { wiz.step--; draw(true); }), (s.setup || s.devices.length > 0) && btn("Einrichtung verlassen", finish, { class: "quiet" }))];
}
async function finish() { accForm = { email: "", password: "" }; await cmd("done"); wiz = null; view = "devices"; draw(true); }
function wayStep() {
  const go = (way) => () => { wiz = { step: 1, way }; accForm = { email: "", password: "" }; draw(true); };
  return [h("h1", {}, "Wie erreichst du dein Zelt?"), h("p", {}, "Govee und andere Bluetooth-Geräte erreichst du direkt oder über einen ESP32. Für WLAN-Geräte wähle das Heimnetz."),
    h("div", { class: "grid" },
      btn([h("b", {}, "Bluetooth am PC"), h("span", {}, "Dieser Rechner steht nah am Zelt, etwa bis zehn Meter, und bleibt an. Nichts zu kaufen.")], go("pc"), { class: "choice" }),
      btn([h("b", {}, "Über einen ESP32"), h("span", {}, "Der Rechner steht woanders. Ein kleines Funkmodul beim Zelt reicht Bluetooth über WLAN oder LAN weiter.")], go("esp"), { class: "choice" }),
      btn([h("b", {}, "Shelly oder Tasmota"), h("span", {}, "Direkt im Heimnetz über die IP-Adresse. Ohne Herstellerkonto.")], go("lan"), { class: "choice" }),
      btn([h("b", {}, "Raspberry Pi am Zelt"), h("span", {}, "Der Pi hat Bluetooth und lässt dieses Programm selbst laufen. Dein PC darf aus sein.")], go("pi"), { class: "choice" }),
      btn([h("b", {}, "Erst mal ansehen"), h("span", {}, "Ein erfundenes Zelt zum Ausprobieren, ganz ohne Gerät.")], async () => { if (s.devices.some((d) => d.driver === "demo") || await cmd("add", { driver: "demo" })) finish(); }, { class: "choice" })),
    card(h("h2", {}, "Freiwillig: über dein Konto beim Hersteller"), h("p", { class: "dim" }, "Läuft über die Cloud des Herstellers und braucht Internet. Bluetooth ist der bessere Weg. Für den Vivosun GrowHub gibt es bisher nur diesen, bei AC Infinity ist er für Controller mit WLAN, die per Bluetooth nicht erreichbar sind."),
      row(Object.entries(CLOUDS).map(([brand, name]) => btn(`${name} verbinden`, () => { wiz = { step: s.accounts.some((a) => a.brand === brand && !a.error) ? 2 : 1, way: "account", brand }; draw(true); }))))];
}
function lanStep() {
  const add = (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    work("Prüfe Gerät …", async () => {
      const result = await cmd("add", data);
      if (result) { wiz.device = result.id; wiz.step = 2; }
    });
  };
  return [h("h1", {}, "Gerät im Heimnetz"), card(
    h("form", { class: "stack", onsubmit: add },
      h("label", { class: "stack" }, "Firmware", h("select", { name: "driver", onchange: e => wiz.driver = e.target.value, value: wiz.driver || "shelly" },
        h("option", { value: "shelly" }, "Shelly"), h("option", { value: "tasmota" }, "Tasmota"))),
      h("label", { class: "stack" }, "Lokale IPv4-Adresse", h("input", { name: "address", required: true, placeholder: "192.168.1.42", value: wiz.ip || "", oninput: e => wiz.ip = e.target.value })),
      small("Nur Geräte ohne HTTP-Passwort. Bestehenden Passwortschutz bitte beibehalten. Die IP findest du im Router."),
      row(h("button", { class: "primary", disabled: !!busy }, busy || "Prüfen und hinzufügen"))))];
}
function lanDevice() {
  const d = s.devices.find(d => d.id === wiz.device);
  return [h("h1", {}, "Gerät hinzugefügt"), d ? card(split(h("h2", {}, d.name), statusTag(d)),
    d.error || (d.status === "verbunden" ? Object.keys(d.outputs).length + " Relais · " + Object.keys(d.sensors).length + " Messwerte" : "Warte auf Gerätestatus …")) : small("Verbinde …"),
    row(btn("Weiter", () => { wiz.step = 3; draw(true); }, { class: "primary", disabled: d?.status !== "verbunden" }))];
}
function piStep() {
  return [h("h1", {}, "Raspberry Pi einrichten"),
    card(h("h2", {}, "Was du brauchst"), h("ul", { style: "margin:0;padding-left:20px" }, h("li", {}, "Einen Raspberry Pi mit Bluetooth: Pi 3, 4, 5 oder Zero 2 W."), h("li", {}, "Raspberry Pi OS in der 64-Bit-Fassung, der Pi ist im Heimnetz."), h("li", {}, "Einen Platz nah am Zelt, höchstens ein paar Meter weg."))),
    card(h("h2", {}, "So geht es"), h("ol", { class: "how" }, h("li", {}, "Den Programmordner von Grower-Cloudbuster auf den Pi kopieren."), h("li", {}, "Auf dem Pi ein Terminal in diesem Ordner öffnen und eingeben: ", h("code", {}, "sh pi/install.sh")), h("li", {}, "Am Ende der Installation stehen die Adresse und der Zugangscode. Die Adresse am Handy oder PC öffnen und den Code eintippen."), h("li", {}, "Dort im ersten Schritt „Bluetooth am PC“ wählen. Gemeint ist dann das Bluetooth des Pi.")),
      small("Der Pi startet das Programm danach von selbst, auch nach einem Stromausfall. Hier an diesem Rechner musst du nichts weiter einrichten."), row(btn("Das hier läuft schon auf dem Pi", () => { wiz = { step: 1, way: "pc" }; draw(true); })))];
}
function accountStep() {
  const field = (id, label, type, key) => h("label", { class: "stack" }, label, h("input", { id, type, value: accForm[key], autocomplete: "off", oninput: (e) => (accForm[key] = e.target.value) }));
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname) || location.protocol === "https:";
  const brand = wiz.brand ?? "acinfinity", name = CLOUDS[brand];
  return [h("h1", {}, `${name}: Konto verbinden`),
    card(row(tag("freiwillig"), tag("über die Cloud des Herstellers", "warn"), tag("braucht Internet", "warn")), h("p", {}, `Es geht nur mit Geräten, die in der ${name}-App mit dem WLAN verbunden sind. Fällt das Internet oder der Dienst aus, geht hier nichts.`),
      h("form", { class: "row", style: "align-items:flex-end", onsubmit: (e) => { e.preventDefault(); work("Wird angemeldet …", async () => { if (await cmd("account.add", { ...accForm, brand })) { accForm = { email: "", password: "" }; wiz.step = 2; } }); } }, field("accmail", "E-Mail", "email", "email"), field("accpass", "Passwort", "password", "password"), h("button", { class: "primary", disabled: !!busy }, busy || "Anmelden")),
      small("Die Zugangsdaten bleiben in einer Datei auf dem Rechner, auf dem dieses Programm läuft. Sie gehen nur an " + name + ". Beim Entfernen des Kontos werden sie gelöscht."),
      brand === "vivosun" && small("Das Programm meldet sich bei Vivosun so an wie deren App. Vivosun sieht das nicht vor und kann es jederzeit abstellen."),
      !local && small("Du bist über das Heimnetz verbunden. Das Passwort geht dabei unverschlüsselt von diesem Gerät zum Programm."))];
}
function accountDevices() {
  const mine = s.accounts.filter((a) => a.brand === (wiz.brand ?? a.brand));
  const list = mine.flatMap((a) => a.controllers.map((c) => ({ ...c, account: a.id }))), bad = mine.find((a) => a.error);
  return [h("h1", {}, "Geräte im Konto"), bad && h("p", { role: "alert" }, bad.error),
    card(list.length ? h("div", { class: "list" }, list.map((c) => h("div", { class: "row split" }, h("div", { class: "grow" }, h("b", {}, c.name), h("br"), small(`${c.model} · ${c.online ? "online" : "offline"} · über die Cloud`)), c.added ? tag("eingerichtet", "ok") : btn("Hinzufügen", () => work("…", () => cmd("add", { account: c.account, address: c.id })), { class: "primary", disabled: !!busy }))))
      : h("p", { class: "dim" }, "In diesem Konto ist kein passendes Gerät."), small("Ist dasselbe Gerät schon per Bluetooth eingerichtet, brauchst du es hier nicht.")),
    row(btn("Weiter", () => { wiz.step = 3; draw(true); }, { class: "primary", disabled: !s.devices.length }))];
}
function pcStep() {
  const ok = s.radio.mode === "pc" && !s.radio.error, mac = /Mac/.test(navigator.platform), linux = /Linux/.test(navigator.platform);
  return [h("h1", {}, "Bluetooth am PC"), card(h("ol", { class: "how" }, h("li", {}, "Bluetooth am Rechner einschalten."), mac && h("li", {}, "Der Mac fragt gleich, ob das Terminal Bluetooth benutzen darf. Bitte erlauben."), linux && h("li", {}, "Unter Linux muss ", h("code", {}, "bluez"), " installiert sein. Das ist es meistens schon."), h("li", {}, "Die Apps der Hersteller am Handy ganz schließen. Die meisten Geräte sprechen nur mit einem zur Zeit.")),
    s.radio.mode === "pc" && s.radio.error && h("p", { role: "alert" }, s.radio.error), ok && tag("Bluetooth läuft", "ok"),
    row(btn(busy || (ok ? "Weiter zu den Geräten" : "Bluetooth prüfen"), async () => { if (ok) { wiz.step = 2; return draw(true); } await work("Wird geprüft …", () => cmd("radio", { mode: "pc" })); }, { class: "primary", disabled: !!busy })))];
}
function espStep() {
  const serial = "serial" in navigator, flash = h("esp-web-install-button", { manifest: "/firmware/manifest.json" }, h("button", { slot: "activate", type: "button", class: "primary" }, "ESP32 bespielen"));
  if (serial && !customElements.get("esp-web-install-button")) import("/vendor/esp-web-tools/install-button.js").catch(() => note("Das Bespiel-Werkzeug konnte nicht geladen werden."));
  const connect = (address, key) => work("Wird verbunden …", async () => { if (await cmd("radio", { mode: "esp", address, key })) { wiz.step = 2; espForm = { address: "", key: "" }; } });
  return [h("h1", {}, "ESP32 einrichten"),
    card(h("h2", {}, "WT32-ETH01 mit Netzwerkkabel"), small("Dieses Board per USB-UART mit dem LAN-Profil einrichten. In secrets.yaml den api_key hinterlegen. Den WLAN-Installer überspringen und direkt bei Schritt 2 verbinden."),
      h("a", { href: "/profiles/grow-wt32.yaml", download: "grow-wt32.yaml" }, "ESPHome-Profil herunterladen")),
    card(h("h2", {}, "Für WLAN-Boards"), h("ul", { style: "margin:0;padding-left:20px" }, h("li", {}, "Ein ESP32-Entwicklungsboard. Es gehen ESP32, S3, C3 und C6. Ein ESP8266 geht nicht, er hat kein Bluetooth."), h("li", {}, "Ein USB-Kabel, das auch Daten überträgt. Reine Ladekabel sind der häufigste Fehler."), h("li", {}, "Ein USB-Netzteil für den Platz am Zelt."))),
    card(h("h2", {}, "1. WLAN-Board bespielen"), serial ? [h("ol", { class: "how" }, h("li", {}, "ESP32 per USB an diesen Rechner stecken."), h("li", {}, "Auf den Knopf drücken und den Anschluss wählen. Er heißt meist CP210x, CH340, USB Serial oder USB JTAG."), h("li", {}, "„Install“ wählen und warten. Das dauert ein paar Minuten, das Kabel dabei stecken lassen."), h("li", {}, "Danach im selben Fenster WLAN-Name und Passwort eintragen. Das Passwort geht direkt auf den ESP32 und wird hier nicht gespeichert. Es muss ein 2,4-GHz-WLAN sein.")), row(flash)]
        : h("p", {}, "Dieser Browser kann keine USB-Geräte bespielen. Öffne ", h("code", {}, "http://localhost:" + location.port), " direkt an dem Rechner in Chrome oder Edge."),
      h("details", {}, h("summary", {}, "Es klappt nicht"), h("ul", { style: "padding-left:20px" }, h("li", {}, "Kein Anschluss in der Liste: anderes Kabel probieren. Danach den Treiber CP210x (Silicon Labs) oder CH340 (WCH) installieren."), h("li", {}, "„Failed to connect“: den Knopf BOOT am Board gedrückt halten, neu starten und loslassen, sobald es losgeht."), h("li", {}, "Linux: Dein Benutzer muss in der Gruppe ", h("code", {}, "dialout"), " sein, danach neu anmelden."))),
      small("Es wird die offizielle Firmware „Bluetooth Proxy“ von ESPHome aufgespielt.")),
    card(h("h2", {}, "2. Verbinden"), h("p", {}, "Steck den ESP32 ans Netzteil, höchstens ein paar Meter vom Zelt entfernt."), s.radio.mode === "esp" && s.radio.online > 0 && row(tag(`${s.radio.online} ESP32 online`, "ok"), btn("Weiter zu den Geräten", () => { wiz.step = 2; draw(true); })),
      row(btn(busy || "Im Heimnetz suchen", () => work("Wird gesucht …", async () => { const r = await cmd("esp.search"); if (r) found = Array.isArray(r) ? r : []; }), { disabled: !!busy, class: "primary" })),
      found && (found.length ? h("div", { class: "list" }, found.map((f) => split(`${f.name} (${f.address})`, f.locked ? btn("Schlüssel eingeben", () => { espForm.address = f.address; draw(true); $("espkey").focus(); }) : btn("Verbinden", () => connect(f.address, ""), { disabled: !!busy })))) : small("Nichts gefunden. Trag die Adresse von Hand ein, sie steht im Router.")),
      h("details", { open: !!espForm.address }, h("summary", {}, "Adresse von Hand eintragen"), h("div", { class: "row", style: "margin-top:12px;align-items:flex-end" }, h("label", { class: "stack" }, "Adresse", h("input", { value: espForm.address, placeholder: "192.168.…", onchange: (e) => (espForm.address = e.target.value) })), h("label", { class: "stack" }, "Schlüssel, falls vergeben", h("input", { id: "espkey", type: "password", value: espForm.key, autocomplete: "off", onchange: (e) => (espForm.key = e.target.value) })), btn("Verbinden", () => connect(espForm.address, espForm.key), { disabled: !!busy }))))];
}
function deviceStep() {
  const list = s.nearby;
  return [h("h1", {}, "Geräte in der Nähe"), s.radio.error && h("p", { role: "alert" }, s.radio.error),
    card(split(h("h2", {}, list.length ? `${list.length} gefunden` : "Suche läuft …"), small("aktualisiert sich von selbst")),
      list.length ? h("div", { class: "list" }, list.map((d) => h("div", { class: "row split" }, h("div", { class: "grow" }, h("b", {}, `${d.brand} ${d.model}`), h("br"), small(d.blocked ?? (d.readonly ? "Nur Messwerte. " : "") + d.proof), " ", small(`· Empfang ${d.rssi > -65 ? "gut" : d.rssi > -80 ? "mittel" : "schwach"}`)), d.added ? tag("eingerichtet", "ok") : !d.blocked && btn("Hinzufügen", () => work("…", () => cmd("add", { address: d.address })), { class: "primary", disabled: !!busy }))))
        : h("p", { class: "dim" }, "Das dauert bis zu einer halben Minute."),
      h("details", {}, h("summary", {}, "Mein Gerät fehlt"), h("ul", { style: "padding-left:20px" }, h("li", {}, "App des Herstellers am Handy ganz schließen und dort kurz Bluetooth ausschalten."), h("li", {}, "Rechner oder ESP32 näher ans Gerät stellen."), h("li", {}, "Vivosun GrowHub: Dafür gibt es bisher keinen offenen Weg ohne Cloud.")))),
    row(btn("Weiter", () => { wiz.step = 3; draw(true); }, { class: "primary", disabled: !s.devices.length }))];
}
function freeStep() {
  const can = s.devices.filter((d) => Object.keys(d.outputs).length);
  const pending = s.devices.filter(d => !Object.keys(d.outputs).length);
  return [h("h1", {}, "Was darf geschaltet werden?"), h("p", {}, "Ohne Freigabe wird nur gelesen. Du kannst das später jederzeit ändern."),
    can.length ? card(h("div", { class: "list" }, can.map((d) => split(h("div", { class: "grow" }, h("b", {}, d.name), h("br"), small(d.proof)), h("button", { id: "f-" + d.id, type: "button", role: "switch", class: "switch", "aria-label": `Schalten freigeben für ${d.name}`, "aria-checked": String(d.writes), onclick: () => cmd("writes", { id: d.id, on: !d.writes }) }))))) : null,
    pending.map(d => card(split(h("b", {}, d.name), statusTag(d)), small(d.error || d.switch_hint || (d.driver === "govee" ? "Govee liefert nur Messwerte." : "Noch keine schaltbaren Ausgänge erkannt.")))) ,
    row(btn("Fertig", finish, { class: "primary" }))];
}

// ── Zeichnen ──────────────────────────────────────────────────
function draw(force) {
  if (!s) return;
  const a = document.activeElement, typing = $("main").contains(a) && (a.tagName === "INPUT" || a.tagName === "SELECT");
  const key = JSON.stringify({ ...s, now: 0, devices: s.devices.map((d) => ({ ...d, age: 0, rssi: 0 })), nearby: wiz?.step === 2 ? s.nearby : 0 });
  if (!force && (typing || edit || key === shown || (wiz?.step === 1 && wiz.way === "esp"))) return;
  shown = key;
  const open = [...document.querySelectorAll("#main details[open]>summary")].map((x) => x.textContent), id = a?.id;
  const tabs = [["devices", "Geräte"], ["rules", "Regeln"], ["diagnosis", "Diagnose"], ["settings", "Einstellungen"]];
  $("head").replaceChildren(h("div", { class: "brand" }, "Grower-", h("em", {}, "Cloudbuster")), wiz ? "" : h("nav", {}, tabs.map(([k, t]) => btn(t, () => { view = k; edit = null; note(""); draw(true); }, { class: view === k ? "sel" : "", "aria-current": view === k ? "page" : null }))));
  $("main").replaceChildren(...(wiz ? wizard() : { devices, rules, diagnosis, settings }[view]()).flat(9).filter(Boolean));
  for (const d of document.querySelectorAll("#main details>summary")) if (open.includes(d.textContent)) d.parentElement.open = true;
  if (id) $(id)?.focus({ preventScroll: true });
}
$("main").addEventListener("focusout", () => setTimeout(() => draw(), 0));
function connect() {
  const ws = new WebSocket(location.origin.replace("http", "ws") + "/api/ws");
  ws.onmessage = (e) => { const first = !s; s = JSON.parse(e.data); if (first) { note(""); if (!s.setup && !wiz) wiz = { step: 0, way: null }; } draw(first); };
  ws.onopen = () => s && note("");
  ws.onclose = async () => { const r = await fetch("/api/state").catch(() => null); if (r?.status === 401) return location.assign("/login"); if (s) note("Verbindung zum Programm verloren. Die Anzeige ist eingefroren."); setTimeout(connect, 2000); };
}
setInterval(() => chart && openChartQuiet(), 60000);
async function openChartQuiet() { const c = chart, r = await fetch(`/api/history?source=${encodeURIComponent(c.source)}&hours=${c.hours}`).catch(() => null); if (r?.ok && chart === c) { c.data = await r.json(); if (view === "devices" && !wiz) draw(true); } }
connect();
