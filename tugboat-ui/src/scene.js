/* The harbor picture on the home page: a tug pushes a task past one buoy per check to the dock.
   Drawn at the box's real size; returns a function that stops the animation. */
export function drawScene(box, svg, count = 8) {
  const W = box.clientWidth;
  const H = box.clientHeight;
  if (!W || !H) return () => {};
  const k = Math.max(0.72, Math.min(1.2, H / 340));
  const n = v => (v * k).toFixed(1);
  const f = v => v.toFixed(1);
  const sea = Math.round(H * 0.46);
  const ty = Math.round(sea + (H - sea) * 0.3);
  const by = Math.round(sea + (H - sea) * 0.74);
  const narrow = W < 560;
  const x0 = W * (narrow ? 0.12 : 0.15);
  const x1 = W * (narrow ? 0.66 : 0.7);
  const dock = Math.round(W * (narrow ? 0.75 : 0.79));
  const bx = Array.from({ length: count }, (_, i) => x0 + ((x1 - x0) * i) / (count - 1));

  let seed = 11;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const streaks = Array.from(
    { length: 16 },
    () =>
      `<rect x="${f(rnd() * W)}" y="${f(sea + 8 + rnd() * (H - sea - 14))}" width="${f(18 + rnd() * 70)}" height="2" rx="1" fill="#fff" opacity=".16"/>`
  ).join("");
  const sheds = [[0, 0.1, 30], [0.1, 0.07, 46], [0.18, 0.12, 24], [0.34, 0.06, 38], [0.42, 0.1, 22], [0.55, 0.07, 32], [0.63, 0.05, 20]]
    .map(b => `<rect x="${f(b[0] * W)}" y="${f(sea - b[2] * k)}" width="${f(b[1] * W)}" height="${f(b[2] * k + 1)}" fill="#cde3e9"/>`)
    .join("");
  const crane = cx => {
    const top = sea - 84 * k;
    return `<path d="M${f(cx)} ${sea}V${f(top)}M${f(cx - 16 * k)} ${f(top + 8 * k)}H${f(cx + 56 * k)}M${f(cx)} ${f(top)}L${f(cx + 48 * k)} ${f(top + 8 * k)}M${f(cx + 42 * k)} ${f(top + 8 * k)}V${f(top + 32 * k)}" fill="none" stroke="#b5d3db" stroke-width="${n(3)}"/>`;
  };
  const deck = ty - 4 * k;
  let piles = "";
  for (let x = dock + 10; x < W; x += 28 * k)
    piles += `<rect x="${f(x)}" y="${f(deck + 10 * k)}" width="${n(4)}" height="${f(H - deck)}" fill="#163944"/>`;
  const sw = Math.max(56 * k, 58);
  const sh = Math.max(28 * k, 26);
  const sx = dock + 6;
  const sy = deck - 34 * k - sh;
  let boxes = "";
  if (W - dock > 150) {
    const cols = ["#0b5e6e", "#d13f14", "#ffc21a", "#0e7c8c", "#d13f14"];
    for (let i = 0, x = sx + sw + 14; x + 40 * k < W - 6 && i < 5; i++, x += 42 * k) {
      boxes += `<rect x="${f(x)}" y="${f(deck - 22 * k)}" width="${n(40)}" height="${n(22)}" fill="${cols[i]}"/><rect x="${f(x)}" y="${f(deck - 22 * k)}" width="${n(40)}" height="${n(2)}" fill="#fff" opacity=".3"/>`;
      if (i % 2 === 0 && x + 46 * k < W - 6)
        boxes += `<rect x="${f(x + 6 * k)}" y="${f(deck - 44 * k)}" width="${n(40)}" height="${n(22)}" fill="${cols[(i + 2) % 5]}"/>`;
    }
  }
  const buoys = bx
    .map(
      (x, i) =>
        `<g class="buoy"><ellipse cx="${f(x)}" cy="${f(by + 8 * k)}" rx="${n(16)}" ry="${n(4)}" fill="#073f4a" opacity=".45"/><rect class="b" x="${f(x - 11 * k)}" y="${f(by - 24 * k)}" width="${n(22)}" height="${n(30)}" rx="${n(6)}"/><rect x="${f(x - 7 * k)}" y="${f(by - 20 * k)}" width="${n(3)}" height="${n(20)}" rx="${n(1.5)}" fill="#fff" opacity=".5"/><circle cx="${f(x)}" cy="${f(by - 29 * k)}" r="${n(4)}" fill="#ffc21a" stroke="#0e2430" stroke-width="1"/><text x="${f(x)}" y="${f(by - 9 * k + 4.6)}" text-anchor="middle">${i}</text></g>`
    )
    .join("");
  const tug = `<g id="tug">
    <ellipse cx="${n(86)}" cy="${n(10)}" rx="${n(96)}" ry="${n(6)}" fill="#073f4a" opacity=".5"/>
    <path d="M${n(-46)} ${n(3)}H${n(-4)}M${n(-34)} ${n(9)}H${n(-6)}" stroke="#fff" stroke-width="${n(2)}" stroke-linecap="round" opacity=".6"/>
    <path d="M${n(96)} ${n(-6)}H${n(170)}L${n(164)} ${n(8)}H${n(100)}Z" fill="#23404a"/>
    <rect x="${n(102)}" y="${n(-34)}" width="${n(60)}" height="${n(28)}" rx="${n(2)}" fill="#fff" stroke="#9dbec7"/>
    <path d="M${n(110)} ${n(-30)}V${n(-10)}M${n(154)} ${n(-30)}V${n(-10)}" stroke="#d8e6ea" stroke-width="${n(2)}"/>
    <text class="tl" x="${n(132)}" y="${f(-20 * k + 4.6)}" text-anchor="middle">Task</text>
    <path d="M0 ${n(-12)}H${n(80)}Q${n(94)} ${n(-12)} ${n(92)} 0L${n(86)} ${n(9)}H${n(8)}Q0 ${n(9)} 0 0Z" fill="#d13f14"/>
    <path d="M${n(3)} ${n(4)}H${n(89)}L${n(86)} ${n(9)}H${n(8)}Q${n(3)} ${n(9)} ${n(3)} ${n(4)}Z" fill="#0e2430"/>
    <path d="M${n(4)} ${n(-11)}H${n(80)}" stroke="#fff" stroke-opacity=".35" stroke-width="${n(1.5)}"/>
    <rect x="${n(88)}" y="${n(-14)}" width="${n(9)}" height="${n(20)}" rx="${n(3)}" fill="#0e2430"/>
    <rect x="${n(20)}" y="${n(-28)}" width="${n(44)}" height="${n(16)}" rx="${n(2)}" fill="#fff"/>
    <rect x="${n(26)}" y="${n(-24)}" width="${n(7)}" height="${n(6)}" fill="#0e7c8c"/><rect x="${n(38)}" y="${n(-24)}" width="${n(7)}" height="${n(6)}" fill="#0e7c8c"/><rect x="${n(50)}" y="${n(-24)}" width="${n(7)}" height="${n(6)}" fill="#0e7c8c"/>
    <rect x="${n(36)}" y="${n(-44)}" width="${n(28)}" height="${n(16)}" rx="${n(2)}" fill="#fff"/>
    <rect x="${n(39)}" y="${n(-40)}" width="${n(22)}" height="${n(6)}" fill="#0e2430"/>
    <rect x="${n(10)}" y="${n(-42)}" width="${n(10)}" height="${n(14)}" fill="#ffc21a"/><rect x="${n(10)}" y="${n(-42)}" width="${n(10)}" height="${n(4)}" fill="#0e2430"/>
    <path d="M${n(58)} ${n(-44)}V${n(-60)}" stroke="#0e2430" stroke-width="${n(2)}"/><circle cx="${n(58)}" cy="${n(-61)}" r="${n(2.5)}" fill="#d13f14"/>
  </g>`;

  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.innerHTML = `<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#dcf0f5"/></linearGradient>
    <linearGradient id="water" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#127f8f"/><stop offset="1" stop-color="#0a4c59"/></linearGradient></defs>
    <rect width="${W}" height="${sea + 1}" fill="url(#sky)"/>
    <circle cx="${f(W * 0.88)}" cy="${f(sea - 60 * k)}" r="${n(30)}" fill="#ffe7a3"/>
    ${sheds}${crane(W * 0.24)}${crane(W * 0.5)}
    <rect y="${sea}" width="${W}" height="${H - sea}" fill="url(#water)"/>
    <rect y="${sea}" width="${W}" height="2" fill="#8cc9d4"/>
    ${streaks}${piles}
    <rect x="${dock}" y="${f(deck)}" width="${W - dock}" height="${n(12)}" fill="#23404a"/>
    <rect x="${dock}" y="${f(deck - 3 * k)}" width="${W - dock}" height="${n(3)}" fill="#6f98a3"/>
    ${boxes}
    <g id="sign"><rect x="${f(sx + sw / 2 - 1.5 * k)}" y="${f(sy + sh)}" width="${n(3)}" height="${f(deck - sy - sh)}" fill="#23404a"/><rect class="sb" x="${f(sx)}" y="${f(sy)}" width="${f(sw)}" height="${f(sh)}" rx="${n(4)}"/><text x="${f(sx + sw / 2)}" y="${f(sy + sh / 2 + 5)}" text-anchor="middle">Ready</text></g>
    ${tug}${buoys}`;

  const g = svg.querySelector("#tug");
  const bs = [...svg.querySelectorAll(".buoy")];
  const sign = svg.querySelector("#sign");
  const start = x0 - 30;
  const end = dock - 2;
  const len = 170 * k;
  const place = p => {
    const front = start + (end - start) * p;
    g.setAttribute("transform", `translate(${f(front - len)} ${ty})`);
    bs.forEach((b, i) => b.classList.toggle("on", front >= bx[i] + 4));
    sign.classList.toggle("on", p >= 1);
  };
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    place(1);
    return () => {};
  }
  const T = 9000;
  const HOLD = 2600;
  const t0 = performance.now();
  const ease = p => (p < 0.5 ? 2 * p * p : 1 - (-2 * p + 2) ** 2 / 2);
  let raf = 0;
  const tick = now => {
    place(ease(Math.min(1, ((now - t0) % (T + HOLD)) / T)));
    raf = requestAnimationFrame(tick);
  };
  place(0);
  raf = requestAnimationFrame(tick);
  return () => cancelAnimationFrame(raf);
}
