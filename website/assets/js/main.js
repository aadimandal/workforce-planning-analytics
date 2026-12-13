/* Staffing Planner — portfolio site interactions.
   Template interactions by Omkar Kulkarni. Adapted for private faculty review.
   All numbers here are synthetic and only illustrate the method. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const $ = (id) => document.getElementById(id);

  // ---------------- theme toggle ----------------
  const toggle = document.querySelector(".theme-toggle");
  if (toggle) {
    toggle.addEventListener("click", () => {
      const root = document.documentElement;
      const dark = root.dataset.theme
        ? root.dataset.theme === "dark"
        : window.matchMedia("(prefers-color-scheme: dark)").matches;
      root.dataset.theme = dark ? "light" : "dark";
      try { localStorage.setItem("theme", root.dataset.theme); } catch (e) { /* storage unavailable */ }
      drawAll();
    });
  }

  // ---------------- synthetic example day ----------------
  // 12 half-hour intervals with a midday peak; MEDIAN is the 50th-percentile demand.
  const SLOTS = ["10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00", "15:30"];
  const MEDIAN = [6, 9, 14, 20, 27, 33, 36, 31, 24, 17, 11, 7];
  const Z = { q80: 0.84, q90: 1.28, q95: 1.645 };           // z-scores of the quantiles
  const RISK = { q80: "20%", q90: "10%", q95: "5%" };
  const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  const rules = { ratio: 5, minStaff: 1, maxStaff: 10, wage: 20 };
  let level = "q90";

  // Spread grows with the level of demand (busier intervals are less predictable).
  const forecast = (q) => MEDIAN.map((m) => Math.round(m + Z[q] * (1.5 + 0.2 * m)));
  const required = (d) => d.map((v) => Math.max(rules.minStaff, Math.ceil(v / rules.ratio)));
  const scheduled = (req) => req.map((r) => Math.min(rules.maxStaff, r));

  function el(name, attrs, parent) {
    const node = document.createElementNS(NS, name);
    for (const k in attrs) node.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(node);
    return node;
  }
  function text(parent, x, y, str, attrs) {
    const t = el("text", Object.assign({ x, y }, attrs || {}), parent);
    t.textContent = str;
    return t;
  }

  // ---------------- interactive chart ----------------
  function drawDemo() {
    const svg = $("demo-chart");
    if (!svg) return;
    // Clear previous drawing but keep the accessible <title>/<desc>.
    [...svg.childNodes].forEach((n) => { if (n.nodeName !== "title" && n.nodeName !== "desc") svg.removeChild(n); });

    const W = 720, H = 320, L = 46, R = 46, T = 18, B = 40;
    const iw = W - L - R, ih = H - T - B;
    const demand = forecast(level), req = required(demand), staff = scheduled(req);
    const maxDemand = 60;
    const maxStaff = Math.max(16, Math.max(...req) + 2);
    const ink = css("--ink"), muted = css("--muted"), line = css("--line"), brand = css("--brand"), warn = css("--warn");
    const n = SLOTS.length, bw = iw / n;
    const y1 = (v) => T + ih - (Math.min(v, maxDemand) / maxDemand) * ih;
    const y2 = (v) => T + ih - (v / maxStaff) * ih;

    const g = el("g", {}, svg);
    for (let v = 0; v <= maxDemand; v += 15) {
      el("line", { x1: L, x2: W - R, y1: y1(v), y2: y1(v), stroke: line, "stroke-width": 1 }, g);
      text(g, L - 8, y1(v) + 4, String(v), { "text-anchor": "end", "font-size": 11, fill: muted });
    }
    const step = maxStaff > 20 ? 5 : 4;
    for (let v = 0; v <= maxStaff; v += step) text(g, W - R + 8, y2(v) + 4, String(v), { "font-size": 11, fill: muted });
    text(g, 12, T + ih / 2, "Demand", { "font-size": 11, fill: muted, transform: `rotate(-90 12 ${T + ih / 2})`, "text-anchor": "middle" });
    text(g, W - 10, T + ih / 2, "Staff", { "font-size": 11, fill: muted, transform: `rotate(90 ${W - 10} ${T + ih / 2})`, "text-anchor": "middle" });

    demand.forEach((v, i) => {
      const x = L + i * bw + bw * 0.18, w = bw * 0.64;
      const short = req[i] > rules.maxStaff;
      const r = el("rect", { x, y: y1(v), width: w, height: T + ih - y1(v), rx: 4, fill: short ? warn : brand, opacity: 0.75 }, g);
      el("title", {}, r).textContent = `${SLOTS[i]}: illustrative demand ${v} units, ${req[i]} staff required, ${staff[i]} scheduled` + (short ? " (capacity limit reached)" : "");
      text(g, L + i * bw + bw / 2, H - B + 18, SLOTS[i], { "text-anchor": "middle", "font-size": 11, fill: muted });
    });

    // maximum-staff line
    el("line", { x1: L, x2: W - R, y1: y2(rules.maxStaff), y2: y2(rules.maxStaff), stroke: warn, "stroke-width": 2, "stroke-dasharray": "6 5" }, g);
    text(g, W - R - 4, y2(rules.maxStaff) - 6, "max staff", { "text-anchor": "end", "font-size": 11, fill: warn, "font-weight": 600 });

    // step line: scheduled staff
    let d = "";
    staff.forEach((s, i) => {
      const x0 = L + i * bw, x1 = x0 + bw, y = y2(s);
      d += (i === 0 ? `M${x0},${y}` : `V${y}`) + `H${x1}`;
    });
    el("path", { d, fill: "none", stroke: ink, "stroke-width": 3, "stroke-linejoin": "round" }, g);
    staff.forEach((s, i) => text(g, L + i * bw + bw / 2, y2(s) - 7, String(s), { "text-anchor": "middle", "font-size": 11, "font-weight": 700, fill: ink }));

    const hours = staff.reduce((a, b) => a + b, 0) * 0.5;
    $("k-hours").textContent = hours.toFixed(1);
    $("k-peak").textContent = Math.max(...staff);
    $("k-cost").textContent = currency.format(hours * rules.wage);
    $("k-short").textContent = req.filter((r) => r > rules.maxStaff).length;
    $("k-risk").textContent = RISK[level];
  }

  // protection level (radio group)
  const radios = [...document.querySelectorAll(".demo-controls button")];
  radios.forEach((btn, index) => {
    btn.tabIndex = btn.dataset.q === level ? 0 : -1;
    btn.addEventListener("click", () => {
      level = btn.dataset.q;
      radios.forEach((option) => {
        const selected = option === btn;
        option.setAttribute("aria-checked", String(selected));
        option.tabIndex = selected ? 0 : -1;
      });
      drawDemo();
    });
    btn.addEventListener("keydown", (e) => {
      const count = radios.length;
      let nextIndex;
      switch (e.key) {
        case "ArrowRight":
        case "ArrowDown":
          nextIndex = (index + 1) % count;
          break;
        case "ArrowLeft":
        case "ArrowUp":
          nextIndex = (index + count - 1) % count;
          break;
        case "Home":
          nextIndex = 0;
          break;
        case "End":
          nextIndex = count - 1;
          break;
        default:
          return;
      }
      e.preventDefault();
      const next = radios[nextIndex];
      next.focus();
      next.click();
    });
  });

  // site-rule sliders
  const sliders = [
    ["s-ratio", "o-ratio", "ratio", (v) => v],
    ["s-min", "o-min", "minStaff", (v) => v],
    ["s-max", "o-max", "maxStaff", (v) => v],
    ["s-wage", "o-wage", "wage", (v) => "$" + v],
  ];
  sliders.forEach(([sid, oid, key, fmt]) => {
    const input = $(sid), out = $(oid);
    if (!input) return;
    const sync = () => {
      rules[key] = Number(input.value);
      // keep min ≤ max
      if (key === "minStaff" && rules.minStaff > rules.maxStaff) { rules.maxStaff = rules.minStaff; $("s-max").value = rules.maxStaff; $("o-max").textContent = rules.maxStaff; }
      if (key === "maxStaff" && rules.maxStaff < rules.minStaff) { rules.minStaff = rules.maxStaff; $("s-min").value = rules.minStaff; $("o-min").textContent = rules.minStaff; }
      out.textContent = fmt(input.value);
      drawDemo();
    };
    input.addEventListener("input", sync);
  });

  // ---------------- hero mini chart ----------------
  function drawHero() {
    const svg = $("hero-chart");
    if (!svg) return;
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    const W = 360, H = 200, L = 8, R = 8, T = 10, B = 22;
    const iw = W - L - R, ih = H - T - B;
    const hi = forecast("q95");
    const lo = forecast("q80").map((v, i) => Math.max(0, MEDIAN[i] - (v - MEDIAN[i])));
    const staff = forecast("q90").map((v) => Math.min(10, Math.max(1, Math.ceil(v / 5))));
    const max = 60, n = SLOTS.length, bw = iw / n;
    const y = (v) => T + ih - (v / max) * ih;
    const ys = (v) => T + ih - (v / 12) * ih;
    const brand = css("--brand"), ink = css("--ink"), muted = css("--muted"), line = css("--line");

    [15, 30, 45].forEach((v) => el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: line }, svg));
    let d = "";
    hi.forEach((v, i) => { const x = L + i * bw + bw / 2; d += (i ? "L" : "M") + x + "," + y(v); });
    for (let i = n - 1; i >= 0; i--) { const x = L + i * bw + bw / 2; d += "L" + x + "," + y(lo[i]); }
    el("path", { d: d + "Z", fill: brand, opacity: 0.22 }, svg);
    let m = "";
    MEDIAN.forEach((v, i) => { const x = L + i * bw + bw / 2; m += (i ? "L" : "M") + x + "," + y(v); });
    el("path", { d: m, fill: "none", stroke: brand, "stroke-width": 2 }, svg);
    let s = "";
    staff.forEach((v, i) => { const x0 = L + i * bw; s += (i ? `V${ys(v)}` : `M${x0},${ys(v)}`) + `H${x0 + bw}`; });
    el("path", { d: s, fill: "none", stroke: ink, "stroke-width": 2.5 }, svg);
    [0, 4, 8].forEach((k) => text(svg, L + k * bw + 4, H - 6, SLOTS[k], { "font-size": 10, fill: muted }));
  }

  function drawAll() { drawHero(); drawDemo(); }
  drawAll();
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", drawAll);
})();
