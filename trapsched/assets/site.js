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
    tip.textContent = `${d.t[i]} UT · ${d.name} ${fmt(d.alt[i], "°")}${am} · Moon ${fmt(d.moon[i], "°")}`;
    const pct = Math.min(Math.max(d.x[i] / d.w * 100, 18), 82);
    tip.style.left = `${pct}%`;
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
