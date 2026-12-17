// Hover crosshair + tooltip on altitude charts
document.querySelectorAll("svg.alt").forEach((svg) => {
  const d = JSON.parse(svg.dataset.series);
  const cross = svg.querySelector(".cross");
  const tip = svg.parentElement.querySelector(".tip");
  const fmt = (v, unit) => (v === null ? "—" : `${v}${unit}`);
  svg.addEventListener("pointermove", (e) => {
    const pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const x = pt.matrixTransform(svg.getScreenCTM().inverse()).x;
    let i = 0;
    for (let k = 1; k < d.x.length; k++) if (Math.abs(d.x[k] - x) < Math.abs(d.x[i] - x)) i = k;
    cross.setAttribute("x1", d.x[i]); cross.setAttribute("x2", d.x[i]);
    cross.style.display = "";
    const am = d.alt[i] !== null && d.alt[i] > 0 && d.am[i] !== null ? ` (X ${d.am[i]})` : "";
    const sep = d.sep && d.sep[i] !== null ? `, ${d.sep[i]}° away` : "";
    tip.textContent = `${d.t[i]} UT · ${d.name} ${fmt(d.alt[i], "°")}${am} · Moon ${fmt(d.moon[i], "°")}${sep}`;
    const pct = Math.min(Math.max(d.x[i] / d.w * 100, 18), 82);
    tip.style.left = `${pct}%`;
    tip.hidden = false;
  });
  svg.addEventListener("pointerleave", () => { cross.style.display = "none"; tip.hidden = true; });
});

// Long-term outlook: one crosshair across all panels, values of the night in the tooltip
document.querySelectorAll("svg.lt").forEach((svg) => {
  const d = JSON.parse(svg.dataset.series);
  const cross = svg.querySelector(".cross");
  const tip = svg.parentElement.querySelector(".tip");
  tip.classList.add("multi");
  const n = d.alpha.length;
  const [y, m, day] = d.start.split("-").map(Number);
  const fmtDate = (i) => new Date(Date.UTC(y, m - 1, day + i)).toLocaleDateString("en-GB",
    { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const v = (x, unit = "") => (x === null ? "—" : `${x}${unit}`);
  // max exposures for the allowed trail, per binning; per site only if the sites differ
  const secs = (t) => (t < 600 ? `${Math.round(t)} s` : `${Math.round(t / 60)} min`);
  const expo = (rate) => {
    if (!d.trails || !d.trails.length || !rate) return "";
    const one = (trail) => d.bins.map((b) => (b === 1 ? "" : `${b}×${b}: `) + secs(60 * b * trail / rate)).join(", ");
    const same = d.trails.every(([, a]) => a === d.trails[0][1]);
    const text = same ? one(d.trails[0][1]) : d.trails.map(([s, a]) => `${s} ${one(a)}`).join("; ");
    return ` (max exposure ${text})`;
  };
  svg.addEventListener("pointermove", (e) => {
    const pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const x = pt.matrixTransform(svg.getScreenCTM().inverse()).x;
    const i = Math.min(Math.max(Math.floor((x - d.x0) / d.dx), 0), n - 1);
    const xi = d.x0 + (i + 0.5) * d.dx;
    cross.setAttribute("x1", xi); cross.setAttribute("x2", xi);
    cross.style.display = "";
    const hours = d.sites.map(([s, h]) => `${s} ${v(h[i], " h")}`).join(" · ");
    const moon = `Moon ${v(d.moon[i], "°")} (${v(d.illum[i], "%")})` + (d.close[i] ? ` ☾ within ${d.sep}° while observable` : "");
    tip.textContent = `Night of ${fmtDate(i)} · ${hours}\n`
      + `${d.mag[0]} ${v(d.mag[1][i])} · rate ${v(d.rate[i], "″/min")}${expo(d.rate[i])} · α ${v(d.alpha[i], "°")} · r ${v(d.r[i], " au")} · Δ ${v(d.delta[i], " au")}\n${moon}`;
    tip.style.left = `${Math.min(Math.max(xi / d.w * 100, 28), 72)}%`;
    tip.hidden = false;
  });
  svg.addEventListener("pointerleave", () => { cross.style.display = "none"; tip.hidden = true; });
});

// Sortable tables: click a header; empty cells always sort last
document.querySelectorAll("table.sortable").forEach((table) => {
  table.querySelectorAll("th").forEach((th, col) => {
    th.addEventListener("click", () => {
      const dir = th.dataset.dir === "asc" ? "desc" : "asc";
      table.querySelectorAll("th").forEach((h) => delete h.dataset.dir);
      th.dataset.dir = dir;
      const key = (row) => {
        const cell = row.cells[col];
        const raw = (cell.dataset.v ?? cell.textContent).trim();
        if (raw === "" || raw === "-") return null;
        const n = Number(raw);
        return Number.isNaN(n) ? raw.toLowerCase() : n;
      };
      const body = table.tBodies[0];
      const rows = [...body.rows];
      rows.sort((a, b) => {
        const ka = key(a), kb = key(b);
        if (ka === null) return kb === null ? 0 : 1;
        if (kb === null) return -1;
        const c = typeof ka === typeof kb ? (ka < kb ? -1 : ka > kb ? 1 : 0) : (typeof ka === "number" ? -1 : 1);
        return dir === "asc" ? c : -c;
      });
      rows.forEach((r) => body.appendChild(r));
    });
  });
});
