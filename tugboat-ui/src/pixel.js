/* Pixel-art harbor scenes: the home page hero at sunset, the band at the top of the other pages and
   the footer at night. A scene is drawn into a small canvas, about 360 pixels wide, that CSS scales
   up with crisp pixels. A frame is a pure function of the time t, so the animation, the still frame
   for reduced motion and the redraw after a resize all use the same code. */

export const CREAM = "#f6f2ea";

const cache = new Map();
/* "#rrggbb" as one pixel of a Uint32Array view on ImageData (RGBA bytes, little-endian) */
function c(hex) {
  let v = cache.get(hex);
  if (v === undefined) {
    const n = parseInt(hex.slice(1), 16);
    v = ((255 << 24) | ((n & 255) << 16) | (n & 0xff00) | (n >>> 16)) >>> 0;
    cache.set(hex, v);
  }
  return v;
}

const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map(v => (v + 0.5) / 16);
const bayer = (x, y) => BAYER[((y & 3) << 2) | (x & 3)];
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
/* A packed pixel moved toward white by k (0 to 1). */
const lift = (p, k) => {
  const ch = s => Math.round(((p >>> s) & 255) + (255 - ((p >>> s) & 255)) * k) << s;
  return ((255 << 24) | ch(16) | ch(8) | ch(0)) >>> 0;
};

/* Stable noise in [0, 1) for a pixel, so shimmer and the dissolving edge never crawl. */
function hash(x, y, s) {
  let h = (Math.imul(x | 0, 374761393) + Math.imul(y | 0, 668265263) + Math.imul(s | 0, 1442695041)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

function rng(seed) {
  let s = seed | 0 || 1;
  return () => {
    s ^= s << 13;
    s ^= s >>> 17;
    s ^= s << 5;
    return (s >>> 0) / 4294967296;
  };
}

const SKY_DUSK = ["#120d2e", "#1a1342", "#241a55", "#33206a", "#47287a", "#5f2f86", "#7b378c", "#9a428b", "#bb5085", "#d9627b", "#ee7d6b", "#f89f60", "#fdc46a"];
const SKY_NIGHT = ["#09081d", "#0d0b26", "#110f30", "#16133a", "#1c1744", "#241b4e", "#2e2058", "#3a2661", "#472c69"];
const WATER_DUSK = ["#73406f", "#5a336a", "#452a63", "#342158", "#271a4c", "#1d1541"];
const WATER_NIGHT = ["#2f2459", "#271e4d", "#201942", "#191437", "#13102d"];
const CLOUD_LIT = ["#e47f86", "#f59d7d", "#ffd09a"];
const CLOUD_MID = ["#7b3c8a", "#a24d8c", "#d6708f"];
const CLOUD_DARK = ["#2f1f5c", "#3a266d", "#4c2f82"];
const WINDOWS = ["#ffd27a", "#ffd27a", "#ffd27a", "#ffb45c", "#ffb45c", "#fff1c2", "#9fd7ff"];
const BOXES = ["#6b3550", "#2f4d66", "#7a5a2e", "#4b3f72", "#7d3b3b", "#365a4f"];

/* 3 by 5 pixel letters for the words painted on the container and the crate */
const FONT = {
  A: [".#.", "#.#", "###", "#.#", "#.#"],
  D: ["##.", "#.#", "#.#", "#.#", "##."],
  E: ["###", "#..", "##.", "#..", "###"],
  K: ["#.#", "#.#", "##.", "#.#", "#.#"],
  R: ["##.", "#.#", "##.", "#.#", "#.#"],
  S: [".##", "#..", ".#.", "..#", "##."],
  T: ["###", ".#.", ".#.", ".#.", ".#."],
  Y: ["#.#", "#.#", ".#.", ".#.", ".#."],
  1: [".#.", "##.", ".#.", ".#.", "###"],
  5: ["###", "#..", "##.", "..#", "##."],
  8: [".#.", "#.#", ".#.", "#.#", ".#."],
  ".": [".", ".", ".", ".", "#"]
};
const textWidth = s => [...s].reduce((w, ch) => w + (FONT[ch] ? FONT[ch][0].length : 3) + 1, -1);

/* kind: "hero" (sunset, the tug and the eight buoys), "band" (a dusk skyline strip) or "footer" (night).
   safe: { right, bottom } in scene pixels, a box the tall parts of the picture keep clear of (text). */
export function buildScene(kind, W, H, safe) {
  const hero = kind === "hero";
  const band = kind === "band";
  const night = kind === "footer";
  const base = new Uint32Array(W * H);
  const r = rng(hero ? 0x2f6b3 : band ? 0x51a9 : 0x7c3d1);

  const put = (b, x, y, col) => {
    if (x >= 0 && y >= 0 && x < W && y < H) b[y * W + x] = col;
  };
  const fill = (b, x, y, w, h, col) => {
    const x0 = Math.max(0, x);
    const x1 = Math.min(W, x + w);
    if (x1 <= x0) return;
    for (let yy = Math.max(0, y), y1 = Math.min(H, y + h); yy < y1; yy++) b.fill(col, yy * W + x0, yy * W + x1);
  };
  const line = (b, x0, y0, x1, y1, col) => {
    const dx = Math.abs(x1 - x0);
    const dy = -Math.abs(y1 - y0);
    const stx = x0 < x1 ? 1 : -1;
    const sty = y0 < y1 ? 1 : -1;
    let e = dx + dy;
    for (;;) {
      put(b, x0, y0, col);
      if (x0 === x1 && y0 === y1) return;
      const e2 = 2 * e;
      if (e2 >= dy) {
        e += dy;
        x0 += stx;
      }
      if (e2 <= dx) {
        e += dx;
        y0 += sty;
      }
    }
  };
  const text = (b, s, x, y, col) => {
    for (const ch of s) {
      const g = FONT[ch];
      if (g) for (let row = 0; row < 5; row++) for (let k = 0; k < g[row].length; k++) if (g[row][k] === "#") put(b, x + k, y + row, col);
      x += (g ? g[0].length : 3) + 1;
    }
  };

  /* ---------- layout ---------- */
  const wide = W > H * 1.15;
  const sb = safe ? safe.bottom : 0;
  const sr = safe ? safe.right : -1;
  const dBot = hero ? Math.max(8, Math.round(H * 0.075)) : band ? Math.max(6, Math.round(H * 0.22)) : 0;
  const dTop = night ? Math.max(8, Math.round(H * 0.14)) : 0;
  const horizon = hero
    ? clamp(Math.max(Math.round(H * 0.56), sb + 10), Math.round(H * 0.42), Math.round(H * 0.74))
    : band
      ? clamp(Math.max(Math.round(H * 0.6), sb + 8), 4, H - dBot)
      : clamp(Math.max(Math.round(H * 0.78), sb + 8), dTop + 8, H - 16);
  const shoreTop = hero ? H - dBot - Math.max(6, Math.round(H * 0.05)) : H;
  const depth = Math.max(4, shoreTop - horizon);
  const sx = Math.round(W * (hero ? (wide ? 0.69 : 0.63) : 0.78));
  const R = hero ? Math.max(7, Math.round(Math.min(W, H * 1.6) * 0.058)) : Math.max(4, Math.round(H * 0.17));
  const sy = horizon - Math.round(R * 0.2);
  // The moon rises on the right, below the footer text: low over the port, half a disc above the water at most.
  const mr = Math.max(4, Math.round(Math.min(H, W * 0.4) * 0.045));
  const mx = Math.round(W * 0.84);
  const my = clamp(Math.max(sb + mr + 3, dTop + Math.round((horizon - dTop) * 0.3)), dTop + mr + 3, horizon - Math.round(mr * 0.4));
  const cityX = night ? 0.46 : sx / W;
  const scale = clamp(W / 360, 0.6, 1.25);

  /* ---------- sky ---------- */
  const S = (night ? SKY_NIGHT : SKY_DUSK).map(c);
  const sn = S.length - 1;
  const gamma = hero ? 1.65 : band ? 1.15 : 1.25;
  const glowR = night ? 0 : R * (hero ? 4.2 : 3.4);
  const glowK = hero ? 3.2 : 2.4;
  const glow = (x, y) => {
    if (!glowR) return 0;
    const gx = (x - sx) / 1.7;
    const gy = y - sy;
    const d = Math.sqrt(gx * gx + gy * gy) / glowR;
    return d < 1 ? (1 - d) * (1 - d) * glowK : 0;
  };
  for (let y = 0; y < horizon; y++) {
    const u = Math.pow(y / horizon, gamma) * sn;
    for (let x = 0; x < W; x++) {
      const t = Math.min(sn, u + glow(x, y));
      const i = t | 0;
      base[y * W + x] = i < sn && t - i > bayer(x, y) ? S[i + 1] : S[i];
    }
  }

  /* ---------- stars ---------- */
  const STAR = [c("#ffffff"), c("#d6cffa"), c("#9488cf")];
  const twinkles = [];
  const starH = Math.max(1, Math.round((night ? horizon - 4 : horizon * (hero ? 0.62 : 0.55)) - dTop));
  const nStars = Math.round((W * starH) / (night ? 70 : hero ? 190 : 120));
  for (let i = 0; i < nStars; i++) {
    const x = Math.floor(r() * W);
    const y = dTop + Math.floor(Math.pow(r(), 1.25) * starH);
    const k = r();
    if (glow(x, y) > 0.35 || (night && Math.hypot(x - mx, y - my) < mr + 3)) continue;
    const behind = x <= sr && y <= sb;
    if (behind && k < 0.72) continue; // behind the text only a few faint stars, so none reads as a speck on a letter
    if (k < 0.2) twinkles.push({ x, y, ph: r() * 6.283, sp: 0.8 + r() * 1.8, big: k < 0.06, sky: base[y * W + x] });
    else put(base, x, y, behind ? lift(base[y * W + x], 0.2) : STAR[k < 0.4 ? 0 : k < 0.72 ? 1 : 2]);
  }

  /* ---------- moon, clouds and the setting sun ---------- */
  if (night) {
    const lit = c("#fff3cf");
    const rim = c("#e3d3a2");
    const halo = c("#2a2160");
    for (let y = -mr - 3; y <= mr + 3; y++)
      for (let x = -mr - 3; x <= mr + 3; x++) {
        const d = Math.sqrt(x * x + y * y);
        if (d > mr + 0.5) {
          if (d < mr + 3.2 && bayer(mx + x, my + y) < 0.35) put(base, mx + x, my + y, halo);
          continue;
        }
        const ox = x - mr * 0.55;
        const oy = y + mr * 0.3;
        if (ox * ox + oy * oy < mr * mr * 0.85) continue; // the shadow that leaves a crescent
        put(base, mx + x, my + y, d > mr - 1 ? rim : lit);
      }
  }

  const clouds = [];
  const nC = hero ? Math.round(W / 20) : band ? Math.round(W / 40) : 0;
  for (let i = 0; i < nC; i++) {
    const len = Math.max(8, Math.round((10 + r() * 44) * (hero ? 1 : 0.65) * scale));
    const near = r() < 0.55;
    const x = Math.round(near ? sx + (r() - 0.5) * W * 0.7 - len / 2 : r() * (W + len) - len);
    const y = Math.round(horizon * (hero ? 0.3 + r() * 0.58 : 0.3 + r() * 0.5));
    const warm = Math.max(0, 1 - Math.abs(x + len / 2 - sx) / (W * 0.42)) * clamp((y / horizon - 0.25) / 0.55, 0, 1);
    clouds.push({ x, y, len, pal: (warm > 0.5 ? CLOUD_LIT : warm > 0.22 ? CLOUD_MID : CLOUD_DARK).map(c), front: r() < 0.5 });
  }
  const cloud = ({ x, y, len, pal }) => {
    fill(base, x + 3, y, len - 6, 1, pal[0]);
    fill(base, x, y + 1, len, 1, pal[1]);
    fill(base, x + 2, y + 2, len - 4, 1, pal[2]);
    if (len > 18) fill(base, x + Math.round(len * 0.3), y - 1, Math.round(len * 0.28), 1, pal[0]);
  };
  clouds.filter(k => !k.front).forEach(cloud);
  if (!night) {
    const SUN = [c("#fff0b8"), c("#ffd98a"), c("#ffb866")];
    for (let y = sy - R; y < horizon; y++) {
      const dy = y - sy;
      const half = Math.floor(Math.sqrt(Math.max(0, R * R - dy * dy)));
      const up = horizon - y;
      if (up < R * 0.5 && up % 3 === 1) continue; // stripes, as the sun sinks into the haze
      const k = (y - (sy - R)) / Math.max(1, horizon - (sy - R));
      fill(base, sx - half, y, half * 2 + 1, 1, SUN[k < 0.35 ? 0 : k < 0.7 ? 1 : 2]);
    }
  }
  clouds.filter(k => k.front).forEach(cloud);

  /* ---------- the city: a hazy far row, then a near row with lit windows ---------- */
  const lights = [];
  const litCol = new Uint8Array(W);
  const towersMax = Math.round(hero ? horizon * 0.4 : band ? horizon * 0.5 : (horizon - dTop) * 0.45);
  const profile = cx => {
    const d = Math.abs(cx - cityX);
    const core = Math.exp(-(d * d) / 0.014);
    const spread = Math.exp(-(d * d) / 0.09) * 0.55;
    const notch = night ? 1 : 1 - 0.85 * Math.exp(-Math.pow((d * W) / (R * 0.85), 2)); // low roofs in front of the sun
    return (0.1 + 0.9 * Math.max(core, spread)) * notch;
  };
  const city = near => {
    const rr = rng(near ? 0x9e37 : 0x4b1d);
    const body = c(night ? (near ? "#100d2a" : "#1a1642") : near ? "#22173f" : "#3a2869");
    const rim = c(night ? "#221c4a" : "#3d2b66");
    const dim = c(night ? "#4b4282" : "#7c4f86");
    let x = -2 - Math.floor(rr() * 4);
    while (x < W) {
      const w = 3 + Math.floor(rr() * (near ? 7 : 9));
      const cx = (x + w / 2) / W;
      let h = towersMax * profile(cx) * (0.45 + 0.55 * rr()) * (near ? 0.92 : 1.08);
      if (x <= sr + 1) h = Math.min(h, horizon - sb - 3);
      h = Math.max(2, Math.round(h));
      const top = horizon - h;
      fill(base, x, top, w, h, body);
      let peak = top;
      if (h > 10 && w >= 5 && rr() < 0.45) {
        const cw = Math.max(1, w - (w > 7 ? 4 : 2));
        const ch = 2 + Math.floor(rr() * 4);
        if (x > sr + 1 || top - ch > sb + 2) {
          fill(base, x + Math.floor((w - cw) / 2), top - ch, cw, ch, body);
          peak = top - ch;
        }
      }
      if (h > 16 && rr() < 0.4) {
        const ax = x + Math.floor(w / 2);
        const ah = 2 + Math.floor(rr() * 6);
        if (x > sr + 1 || peak - ah > sb + 2) {
          fill(base, ax, peak - ah, 1, ah, body);
          if (near) lights.push({ x: ax, y: peak - ah - 1, ph: rr() * 6.283 });
        }
      }
      if (near) {
        if (!night && h > 6) fill(base, cx < cityX ? x + w - 1 : x, top + 1, 1, h - 2, rim);
        for (let yy = top + 2; yy < horizon - 1; yy += 2)
          for (let xx = x + 1; xx < x + w - 1; xx += 2)
            if (rr() < (night ? 0.42 : 0.3)) {
              put(base, xx, yy, c(WINDOWS[Math.floor(rr() * WINDOWS.length)]));
              if (xx >= 0 && xx < W) litCol[xx]++;
            }
      } else if (h > 6) {
        for (let yy = top + 3; yy < horizon - 2; yy += 3) for (let xx = x + 1; xx < x + w - 1; xx += 3) if (rr() < 0.12) put(base, xx, yy, dim);
      }
      x += w + (rr() < 0.18 ? 1 + Math.floor(rr() * 2) : 0);
    }
  };
  city(false);
  city(true);

  /* ---------- the container port: quay, stacked boxes and gantry cranes ---------- */
  if (!band) {
    const x0 = Math.round(W * (wide || night ? 0.84 : 0.8));
    const dark = c(night ? "#0c0a20" : "#1a1236");
    fill(base, x0 - 2, horizon - 2, W, 2, dark);
    for (let x = x0; x < W; x += 5) {
      const tiers = 1 + Math.floor(r() * 3);
      for (let k = 0; k < tiers; k++) fill(base, x, horizon - 4 - k * 2, 4, 2, c(BOXES[Math.floor(r() * BOXES.length)]));
    }
    const cranes = W > 220 ? [x0 + 2, x0 + 2 + Math.round(W * 0.085)] : [x0 + 4];
    for (const q of cranes) {
      let hc = Math.round(Math.min(34, towersMax * 0.8));
      if (q - 9 <= sr + 1) hc = Math.min(hc, horizon - sb - 10);
      if (hc < 12) continue;
      const top = horizon - hc;
      fill(base, q, top, 1, hc, dark);
      fill(base, q + 7, top, 1, hc, dark);
      fill(base, q, top + Math.round(hc * 0.45), 8, 1, dark);
      line(base, q, top + Math.round(hc * 0.45), q + 7, horizon - 3, dark);
      fill(base, q - 9, top, 27, 2, dark);
      fill(base, q + 1, top - 3, 6, 3, dark);
      const ax = q + 3;
      const ay = top - 8;
      line(base, q + 1, top - 1, ax, ay, dark);
      line(base, q + 6, top - 1, ax, ay, dark);
      line(base, ax, ay, q + 17, top, dark);
      line(base, ax, ay, q - 9, top, dark);
      lights.push({ x: ax, y: ay - 1, ph: q });
    }
  }

  /* ---------- water ---------- */
  const WT = (night ? WATER_NIGHT : WATER_DUSK).map(c);
  const wn = WT.length - 1;
  for (let y = horizon; y < shoreTop; y++) {
    const u = Math.pow((y - horizon) / depth, 0.8) * wn;
    const i = Math.min(wn, u | 0);
    for (let x = 0; x < W; x++) base[y * W + x] = i < wn && u - i > bayer(x, y) ? WT[i + 1] : WT[i];
  }
  fill(base, 0, horizon, W, 1, c(night ? "#3b2d6e" : "#9a5280"));

  /* ---------- the near shore: grass, flowers, a pier with a lamp, crates and a gull ---------- */
  const flies = [];
  if (hero) {
    const G = ["#141f2a", "#1a2b33", "#21393c", "#2c4d47", "#447055"].map(c);
    fill(base, 0, shoreTop, W, H - shoreTop, G[0]);
    for (let x = 0; x < W; x++) {
      const tuft = Math.floor(hash(x, 3, 9) * 3) + (hash(x, 5, 9) < 0.12 ? 3 : 0);
      for (let k = 0; k < tuft; k++) put(base, x, shoreTop - 1 - k, k === tuft - 1 ? G[4] : G[2]);
      for (let y = shoreTop; y < H; y++) {
        const v = hash(x, y, 13);
        if (v < 0.08) put(base, x, y, G[1]);
        else if (v < 0.11) put(base, x, y, G[2]);
        else if (v < 0.116) put(base, x, y, G[3]);
      }
    }
    const FLOWERS = ["#b38cff", "#ff9ad5", "#ffd1f0", "#ffcf6b"].map(c);
    for (let i = 0; i < W / 8; i++) {
      const x = Math.floor(r() * W);
      const y = shoreTop + 1 + Math.floor(r() * Math.max(1, H - dBot - shoreTop));
      put(base, x, y, FLOWERS[Math.floor(r() * FLOWERS.length)]);
      put(base, x, y + 1, G[3]);
    }

    const px1 = Math.round(W * (wide ? 0.27 : 0.45));
    const deckY = shoreTop - 6;
    const lampX = Math.round(px1 * 0.74);
    const lampY = deckY - 15;
    const GI = c("#d49473");
    const GO = c("#80506f");
    for (let y = lampY - 11; y <= lampY + 11; y++)
      for (let x = lampX - 11; x <= lampX + 11; x++) {
        const d = Math.hypot(x - lampX, (y - lampY) * 1.1) / 11;
        if (d >= 1) continue;
        const v = (1 - d) * (1 - d);
        if (v > bayer(x, y) * 1.3) put(base, x, y, v > 0.45 ? GI : GO);
      }
    const POST = c("#33202d");
    for (let x = 2; x < px1 - 1; x += 7) {
      fill(base, x, deckY + 3, 2, shoreTop - deckY - 1, POST);
      put(base, x + 1, deckY + 4, c("#6b4433"));
    }
    fill(base, 0, deckY, px1, 1, c("#b07d52"));
    fill(base, 0, deckY + 1, px1, 2, c("#6e4636"));
    fill(base, 0, deckY + 3, px1, 1, c("#3a2430"));
    for (let x = 4; x < px1; x += 6) put(base, x, deckY + 1, c("#553528"));

    const IRON = c("#2a2033");
    fill(base, lampX, lampY + 2, 1, deckY - lampY - 2, IRON);
    fill(base, lampX - 1, lampY - 1, 3, 1, IRON);
    fill(base, lampX - 1, lampY + 1, 3, 1, IRON);
    fill(base, lampX - 1, deckY - 1, 3, 1, IRON);
    put(base, lampX - 1, lampY, c("#ffcf6b"));
    put(base, lampX, lampY, c("#fff3c4"));
    put(base, lampX + 1, lampY, c("#ffcf6b"));

    const crate = (x, y, w, h, body, slat) => {
      fill(base, x, y, w, h, c(body));
      fill(base, x, y, w, 1, c(slat));
      fill(base, x, y + h - 1, w, 1, c(slat));
      fill(base, x, y, 1, h, c(slat));
      fill(base, x + w - 1, y, 1, h, c(slat));
    };
    const cx0 = Math.max(2, Math.round(px1 * 0.1));
    crate(cx0, deckY - 8, 19, 8, "#a8743f", "#7a4f2a");
    text(base, "8.5.1", cx0 + 2, deckY - 6, c("#4a2c17"));
    crate(cx0 + 4, deckY - 13, 10, 5, "#956237", "#6c4526");
    const gull = c("#f4eff8");
    put(base, cx0 + 8, deckY - 16, gull);
    put(base, cx0 + 9, deckY - 16, gull);
    fill(base, cx0 + 7, deckY - 15, 3, 1, gull);
    put(base, cx0 + 10, deckY - 15, c("#f2a33a"));
    fill(base, cx0 + 7, deckY - 14, 2, 1, c("#a99fbf"));
    const bx = px1 - 7;
    fill(base, bx, deckY - 3, 3, 3, IRON);
    put(base, bx, deckY - 3, c("#4a3a55"));
    fill(base, bx + 3, deckY - 2, 3, 2, c("#c9a46a"));
    put(base, bx + 4, deckY - 2, c("#8f6f45"));

    for (let i = 0; i < Math.round(W / 24); i++) flies.push({ x: Math.round(W * (0.4 + r() * 0.6)), y: shoreTop - 3 - Math.floor(r() * 12), ph: r() * 6.283 });
  }

  // A twinkling star behind a cloud or a tower stays hidden.
  const stars = twinkles.filter(s => base[s.y * W + s.x] === s.sky);

  /* ---------- the edge that dissolves into the cream page ---------- */
  const holes = [];
  for (let y = H - dBot; y < H; y++) {
    const p = (y - (H - dBot) + 1) / dBot;
    for (let x = 0; x < W; x++) {
      const n = 0.65 * hash(x, y, 11) + 0.35 * hash(x >> 1, y >> 1, 12);
      if (y >= H - 2 || n < p * p * 1.05 + p * 0.08) holes.push(y * W + x);
    }
  }
  for (let y = 0; y < dTop; y++) {
    const p = (dTop - y) / dTop;
    for (let x = 0; x < W; x++) {
      const n = 0.65 * hash(x, y, 21) + 0.35 * hash(x >> 1, y >> 1, 22);
      if (y < 2 || n < p * p * 1.05 + p * 0.08) holes.push(y * W + x);
    }
  }
  const mask = Int32Array.from(holes);
  const CR = c(CREAM);

  /* ---------- moving parts ---------- */
  const RED = c("#ff4d5e");
  const REF = (night ? ["#e9e2ff", "#a99ee6", "#6f63a8"] : ["#ffe2a0", "#f8a865", "#d9706a"]).map(c);
  const WR1 = c("#ffd27a");
  const WR2 = c("#a8705a");
  const RIP = c(night ? "#3b3170" : "#5e3b80");
  const FOAM = ["#e9e2f5", "#b3a7d6", "#7d6fae"].map(c);
  const SMOKE = ["#b4a9c8", "#8a7fa6", "#5f5583"].map(c);
  const FLY = c("#eaff8a");
  const FLY_DIM = c("#8fae5a");
  const B = {
    pole: c("#2a2238"),
    top: c("#efe3d0"),
    band: c("#d9472b"),
    shade: c("#b9a58f"),
    ripple: c("#7a4f8e"),
    green: c("#7dffb0"),
    halo: c("#3fbf7f"),
    amber: c("#ffb547"),
    amberDim: c("#7a4a3a")
  };
  const T = {
    lit: c("#f2733f"),
    hull: c("#d9472b"),
    dark: c("#a8321f"),
    keel: c("#5a1a1a"),
    fender: c("#15101f"),
    cream: c("#efe3d0"),
    shade: c("#c6b49e"),
    win: c("#ffd36b"),
    roof: c("#3a3352"),
    mast: c("#2a2238"),
    light: c("#fff3c4"),
    lightDim: c("#8f86a8"),
    stack: c("#1b1530"),
    stripe: c("#f39065"),
    deck: c("#4a4466"),
    barge: c("#2c2645"),
    bargeDark: c("#1d1934"),
    boxTop: c("#ffd37a"),
    box: c("#f2b33d"),
    boxShade: c("#cf8f2c"),
    boxText: c("#4a2a12")
  };

  const buoys = hero ? Array.from({ length: 8 }, (_, i) => ({ x: Math.round(W * (0.12 + i * 0.108)), y: horizon + Math.round(depth * 0.3) + Math.round(Math.sin(i * 1.3) * 1.5) })) : [];
  const tugY = hero ? horizon + Math.round(depth * 0.58) : H - 4;
  const period = 26;
  const still = hero ? (period * W) / (W + 80) : 4;

  const buoy = (out, x, y, light, passed) => {
    put(out, x, y - 6, light);
    if (passed) {
      put(out, x - 1, y - 6, B.halo);
      put(out, x + 1, y - 6, B.halo);
      put(out, x, y - 7, B.halo);
    }
    put(out, x, y - 5, B.pole);
    fill(out, x - 1, y - 4, 3, 1, B.top);
    fill(out, x - 1, y - 3, 3, 1, B.band);
    fill(out, x - 2, y - 2, 5, 1, B.top);
    fill(out, x - 2, y - 1, 5, 1, B.shade);
    fill(out, x - 3, y, 7, 1, B.ripple);
    if (passed) put(out, x, y + 1, B.halo); // the green light, reflected in the water
  };

  /* The tug (stern at x, waterline at wl) pushing a barge that carries one container with a word on it. */
  const tug = (out, x, wl, t, label, moving) => {
    const o = wl - 13;
    const F = (dx, dy, w, h, col) => fill(out, x + dx, o + dy, w, h, col);
    for (let k = 0; k < 5; k++) {
      const age = (t * 0.9 + k * 0.62) % 3.1;
      const big = age < 1.6 ? 2 : 1;
      fill(out, x + 2 - Math.round(age * 2.4), o + 3 - Math.round(age * 2.6), big, big, SMOKE[age < 1 ? 0 : age < 2 ? 1 : 2]);
    }
    F(20, 11, 28, 1, T.deck);
    F(20, 12, 27, 1, T.barge);
    F(21, 13, 24, 1, T.bargeDark);
    F(22, 3, 24, 1, T.boxTop);
    F(22, 4, 24, 6, T.box);
    F(22, 10, 24, 1, T.boxShade);
    F(22, 4, 1, 6, T.boxShade);
    F(45, 4, 1, 6, T.boxShade);
    text(out, label, x + 22 + Math.floor((24 - textWidth(label)) / 2), o + 5, T.boxText);
    F(1, 10, 18, 1, T.lit);
    F(0, 11, 19, 1, T.hull);
    F(1, 12, 18, 1, T.dark);
    F(3, 13, 15, 1, T.keel);
    F(19, 8, 1, 5, T.fender);
    F(5, 6, 10, 3, T.cream);
    F(5, 9, 10, 1, T.shade);
    for (let k = 6; k <= 12; k += 2) F(k, 7, 1, 1, T.win);
    F(7, 3, 8, 1, T.roof);
    F(8, 4, 6, 2, T.cream);
    F(9, 4, 4, 1, T.win);
    F(11, 1, 1, 2, T.mast);
    F(11, 0, 1, 1, Math.sin(t * 3) > 0 ? T.light : T.lightDim);
    F(2, 4, 2, 6, T.stack);
    F(2, 6, 2, 1, T.stripe);
    if (moving) {
      const wf = Math.floor(t * 6);
      for (let d = 1; d <= 16; d++) if (hash(d, wf, 21) > 0.3 + d * 0.035) put(out, x - d, wl - (d & 1), FOAM[d < 5 ? 0 : d < 10 ? 1 : 2]);
      put(out, x + 48, wl - 1, FOAM[0]);
      put(out, x + 48, wl, FOAM[1]);
      put(out, x + 49, wl, FOAM[2]);
    }
  };

  function render(t, out) {
    out.set(base);
    const fi = Math.floor(t * 3);

    for (const s of stars) {
      const v = Math.sin(t * s.sp + s.ph);
      if (v > -0.3) put(out, s.x, s.y, v > 0.5 ? STAR[0] : STAR[1]);
      if (s.big && v > 0.55) {
        put(out, s.x - 1, s.y, STAR[2]);
        put(out, s.x + 1, s.y, STAR[2]);
        put(out, s.x, s.y - 1, STAR[2]);
        put(out, s.x, s.y + 1, STAR[2]);
      }
    }
    for (const L of lights) if (Math.sin(t * 2.4 + L.ph) > 0.2) put(out, L.x, L.y, RED);

    // water: drifting ripples, then the long reflection of the sun or the moon, then the city lights
    const top = horizon + 1;
    const span = Math.max(1, shoreTop - top);
    const per = Math.max(2, Math.round(W / 45));
    for (let y = top + 2; y < shoreTop; y += 3)
      for (let k = 0; k < per; k++) {
        const sp = (1.5 + hash(k, y, 9) * 3.5) * (k & 1 ? 1 : -1);
        const x = Math.floor((((hash(k, y, 7) * W + t * sp) % W) + W) % W);
        fill(out, x, y, 2 + Math.floor(hash(k, y, 8) * 4), 1, RIP);
      }
    const rx = night ? mx : sx;
    const rw = night ? mr * 1.4 : R * 1.2;
    for (let y = top; y < shoreTop; y += 2) {
      const k = (y - top) / span;
      const w = Math.max(1, Math.round(rw * (1.1 - 0.7 * k)));
      const j = Math.round((hash(y, fi, 3) - 0.5) * 3);
      const col = REF[k < 0.22 ? 0 : k < 0.55 ? 1 : 2];
      for (let x = rx - w + j; x <= rx + w + j; x++) if (hash(x, y, fi) > 0.25 + k * 0.4) put(out, x, y, col);
    }
    const reach = Math.max(2, Math.round(span * (night ? 0.6 : 0.42)));
    for (let x = 0; x < W; x++) {
      const n = litCol[x];
      if (!n) continue;
      const pr = Math.min(0.55, n * 0.08);
      for (let y = top; y < top + reach && y < shoreTop; y++)
        if (hash(x, y, fi + 31) < pr * (1 - (y - top) / reach)) put(out, x, y, hash(x, y, 5) < 0.25 ? WR1 : WR2);
    }

    if (hero) {
      // One crossing every 26 seconds. A buoy's light turns green once the task has passed it.
      const p = (t % period) / period;
      const tx = Math.round(-60 + p * (W + 80));
      const front = tx + 48;
      buoys.forEach((b, i) => {
        const bob = Math.sin(t * 2 + i * 1.7) > 0.6 ? -1 : 0;
        const passed = front > b.x + 2;
        buoy(out, b.x, b.y + bob, passed ? B.green : Math.sin(t * 4 + i * 0.8) > -0.2 ? B.amber : B.amberDim, passed);
      });
      tug(out, tx, tugY + (Math.sin(t * 2.6) > 0.75 ? -1 : 0), t, "TASK", true);
      for (const f of flies) {
        const v = Math.sin(t * 1.6 + f.ph);
        if (v > 0.2) put(out, f.x + Math.round(Math.sin(t * 0.5 + f.ph) * 3), f.y + Math.round(Math.cos(t * 0.7 + f.ph * 1.3) * 2), v > 0.65 ? FLY : FLY_DIM);
      }
    }
    if (night) tug(out, Math.round(W * 0.56), tugY + (Math.sin(t * 1.3) > 0.8 ? -1 : 0), t, "READY", false);

    for (let i = 0; i < mask.length; i++) out[mask[i]] = CR;
  }

  return { render, still };
}
