// Canadian landmarks and skylines: one hand-painted signature silhouette per city (CN-style tower for Toronto, the
// inclined stadium tower for Montréal, a château on a cliff for Québec, ...). Everything here is an ORIGINAL stylised
// recreation drawn with Canvas 2D paths: no photos, logos, trademarks or names on the art. Painted once per
// (landmark, size bucket) into the shared sprite cache (sprites.js) and stamped over the city tiles by map.js.
//
//   LANDMARKS                       [{id, name, cma?, muni?, x, y, dx, dy, scale, minRpx, paint}]  (x, y in map km)
//   LANDMARK_BOX                    sprite box in art units (anchor = ground under the landmark)
//   drawLandmark(ctx, id, x, y, k)  k = km per art unit (map.js uses R · 0.6 · scale)
//   drawLandmarks(ctx, w, {Rpx, s, vp})   every landmark in view at this zoom
//
// Art units: ground at y = 0, up is negative, about 2.8 units tall and 3 wide. Light comes from the upper left.
import { bucketPx, deviceScale, getSprite, drawSprite } from "./sprites.js";
import { cityIsDot } from "./city.js";

const TAU = Math.PI * 2;
export const LANDMARK_BOX = { x0: -1.55, y0: -3.05, x1: 1.55, y1: 0.5 };

// --- painting helpers ------------------------------------------------------------------------------------------------

const INK = "rgba(28,20,10,.92)";
function ink(g, upx, wPx = 1, col = INK) {
  g.lineWidth = wPx / upx;
  g.strokeStyle = col;
  g.stroke();
}
function fillInk(g, upx, fill, wPx = 1) {
  g.fillStyle = fill;
  g.fill();
  ink(g, upx, wPx);
}
function poly(g, pts) {
  g.beginPath();
  pts.forEach(([x, y], k) => (k ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.closePath();
}
function rect(g, x, y, w, h) {
  g.beginPath();
  g.rect(x, y, w, h);
}
/** Soft ground shadow + an oval pad of `col` the landmark stands on. */
function pad(g, upx, rx = 1.3, col = "#8fa65a", ry = 0.3) {
  g.fillStyle = "rgba(18,12,4,.28)";
  g.beginPath();
  g.ellipse(0.08, 0.1, rx * 1.04, ry * 1.1, 0, 0, TAU);
  g.fill();
  g.beginPath();
  g.ellipse(0, 0.04, rx, ry, 0, 0, TAU);
  g.fillStyle = col;
  g.fill();
  ink(g, upx, 0.7, "rgba(40,28,10,.55)");
}
/** A water band (lake / harbour / river) along the front of the pad. */
function waterFront(g, upx, y0 = 0.06, rx = 1.3, ry = 0.3, col = "#3f83b3") {
  g.save();
  g.beginPath();
  g.ellipse(0, 0.04, rx, ry, 0, 0, TAU);
  g.clip();
  g.fillStyle = col;
  g.fillRect(-rx, y0, rx * 2, ry * 2);
  g.strokeStyle = "rgba(235,248,255,.7)";
  g.lineWidth = 1 / upx;
  for (let k = 0; k < 5; k++) {
    const x = -rx * 0.8 + k * rx * 0.4, y = y0 + 0.08 + (k % 2) * 0.07;
    g.beginPath();
    g.moveTo(x, y);
    g.lineTo(x + 0.18, y);
    g.stroke();
  }
  g.restore();
}
/** A building block with a darker right face and window dots. */
function block(g, upx, x, y, w, h, col, { side = 0.12, win = "rgba(255,240,190,.75)", roof = null, rows = 0 } = {}) {
  // right face
  if (side) {
    poly(g, [[x + w, y], [x + w + side, y - side * 0.5], [x + w + side, y - h - side * 0.5], [x + w, y - h]]);
    fillInk(g, upx, shadeCol(col, -0.28), 0.8);
  }
  rect(g, x, y - h, w, h);
  fillInk(g, upx, col, 0.9);
  if (roof) {
    poly(g, [[x, y - h], [x + side, y - h - side * 0.5], [x + w + side, y - h - side * 0.5], [x + w, y - h]]);
    fillInk(g, upx, roof, 0.7);
  }
  const n = rows || Math.floor(h / 0.16);
  if (win && n > 0 && w > 0.12) {
    g.fillStyle = win;
    const cols = Math.max(1, Math.floor(w / 0.11));
    const dx = w / cols, dy = h / (n + 0.5);
    const sz = Math.max(0.6 / upx, Math.min(dx, dy) * 0.38);
    for (let r = 0; r < n; r++) for (let c = 0; c < cols; c++) g.fillRect(x + dx * (c + 0.5) - sz / 2, y - h + dy * (r + 0.6), sz, sz);
  }
}
function shadeCol(hex, f) {
  const n = parseInt(hex.slice(1), 16);
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => Math.round(f < 0 ? v * (1 + f) : v + (255 - v) * f));
  return `rgb(${ch.join(",")})`;
}
/** A glass tower: vertical gradient and a diagonal glint. */
function glass(g, upx, x, y, w, h, col = "#6fa3c4", top = null) {
  block(g, upx, x, y, w, h, col, { win: null });
  const gr = g.createLinearGradient(x, y - h, x + w, y);
  gr.addColorStop(0, "rgba(255,255,255,.45)");
  gr.addColorStop(0.5, "rgba(255,255,255,0)");
  gr.addColorStop(1, "rgba(0,20,40,.2)");
  g.fillStyle = gr;
  g.fillRect(x, y - h, w, h);
  g.strokeStyle = "rgba(255,255,255,.35)";
  g.lineWidth = 0.7 / upx;
  for (let yy = y - h + 0.12; yy < y - 0.05; yy += 0.12) {
    g.beginPath();
    g.moveTo(x + 0.02, yy);
    g.lineTo(x + w - 0.02, yy);
    g.stroke();
  }
  if (top) top();
}
function dome(g, upx, x, y, r, col, { lantern = true, drum = 0 } = {}) {
  if (drum) {
    rect(g, x - r * 0.9, y - drum, r * 1.8, drum);
    fillInk(g, upx, "#e9dcc0", 0.8);
    g.fillStyle = "rgba(90,70,40,.45)";
    for (let k = -2; k <= 2; k++) g.fillRect(x + k * r * 0.34 - 0.012, y - drum * 0.85, 0.024, drum * 0.7);
    y -= drum;
  }
  g.beginPath();
  g.moveTo(x - r, y);
  g.bezierCurveTo(x - r, y - r * 1.25, x + r, y - r * 1.25, x + r, y);
  g.closePath();
  const gr = g.createLinearGradient(x - r, y - r, x + r, y);
  gr.addColorStop(0, shadeCol(col, 0.35));
  gr.addColorStop(1, shadeCol(col, -0.25));
  g.fillStyle = gr;
  g.fill();
  ink(g, upx, 0.9);
  if (lantern) {
    rect(g, x - r * 0.12, y - r * 1.12, r * 0.24, r * 0.22);
    fillInk(g, upx, "#efe4c6", 0.6);
    g.beginPath();
    g.moveTo(x, y - r * 1.12);
    g.lineTo(x, y - r * 1.35);
    ink(g, upx, 0.8);
  }
}
function tree(g, upx, x, y, r, col = "#4f7a35") {
  g.beginPath();
  g.arc(x, y - r, r, 0, TAU);
  fillInk(g, upx, col, 0.7);
  g.beginPath();
  g.arc(x - r * 0.3, y - r * 1.3, r * 0.4, 0, TAU);
  g.fillStyle = "rgba(255,255,220,.22)";
  g.fill();
}
function pine(g, upx, x, y, h, col = "#2f5a3a") {
  poly(g, [[x, y - h], [x + h * 0.3, y - h * 0.4], [x + h * 0.16, y - h * 0.4], [x + h * 0.36, y], [x - h * 0.36, y], [x - h * 0.16, y - h * 0.4], [x - h * 0.3, y - h * 0.4]]);
  fillInk(g, upx, col, 0.7);
}
/** Mountain range backdrop; peaks = [[x, h], ...] at baseline y. */
function range(g, upx, peaks, y, col = "#7d8798", snow = true) {
  for (const [x, h, wd = h * 0.9] of peaks) {
    poly(g, [[x - wd, y], [x, y - h], [x + wd, y]]);
    fillInk(g, upx, col, 0.9);
    poly(g, [[x, y - h], [x + wd, y], [x + wd * 0.2, y]]);
    g.fillStyle = "rgba(0,0,0,.16)";
    g.fill();
    if (snow) {
      poly(g, [[x, y - h], [x + wd * 0.3, y - h * 0.68], [x + wd * 0.1, y - h * 0.74], [x - wd * 0.05, y - h * 0.64], [x - wd * 0.3, y - h * 0.7]]);
      fillInk(g, upx, "#f4f6f8", 0.6);
    }
  }
}
function gableHouse(g, upx, x, y, w, h, wall, roof) {
  rect(g, x, y - h, w, h);
  fillInk(g, upx, wall, 0.8);
  poly(g, [[x - 0.03, y - h], [x + w / 2, y - h - w * 0.55], [x + w + 0.03, y - h]]);
  fillInk(g, upx, roof, 0.8);
  g.fillStyle = "rgba(255,240,190,.85)";
  g.fillRect(x + w * 0.3, y - h * 0.7, w * 0.4, h * 0.3);
}
function boat(g, upx, x, y, l, hull = "#b8432f", cabin = "#efe4c6") {
  g.beginPath();
  g.moveTo(x - l, y - 0.05);
  g.lineTo(x + l, y - 0.07);
  g.lineTo(x + l * 0.75, y + 0.04);
  g.lineTo(x - l * 0.8, y + 0.04);
  g.closePath();
  fillInk(g, upx, hull, 0.8);
  rect(g, x - l * 0.3, y - 0.05 - l * 0.35, l * 0.5, l * 0.35);
  fillInk(g, upx, cabin, 0.6);
}
function lighthouse(g, upx, x, y, h, stripe = "#c8352a") {
  const w0 = h * 0.2, w1 = h * 0.13;
  poly(g, [[x - w0, y], [x - w1, y - h], [x + w1, y - h], [x + w0, y]]);
  fillInk(g, upx, "#f4efe4", 0.9);
  g.save();
  g.clip();
  g.fillStyle = stripe;
  g.fillRect(x - w0, y - h * 0.62, w0 * 2, h * 0.2);
  g.fillRect(x - w0, y - h * 0.22, w0 * 2, h * 0.2);
  g.fillStyle = "rgba(0,0,0,.14)";
  g.fillRect(x, y - h, w0, h);
  g.restore();
  rect(g, x - w1 * 1.1, y - h - h * 0.16, w1 * 2.2, h * 0.16);
  fillInk(g, upx, "#ffe58a", 0.8);
  poly(g, [[x - w1 * 1.3, y - h - h * 0.16], [x, y - h - h * 0.32], [x + w1 * 1.3, y - h - h * 0.16]]);
  fillInk(g, upx, stripe, 0.8);
}

// --- the landmarks ---------------------------------------------------------------------------------------------------

function paintToronto(g, upx) {
  pad(g, upx, 1.4, "#94a462");
  waterFront(g, upx, 0.12, 1.4, 0.3);
  // downtown towers behind
  const T = [[-1.15, 0.22, 1.0, "#8fa0ae"], [-0.92, 0.2, 1.45, "#6f8fa8"], [-0.68, 0.22, 1.15, "#c9b68a"], [0.3, 0.22, 1.25, "#7a98b2"],
    [0.55, 0.2, 1.7, "#5f7f9c"], [0.8, 0.24, 1.05, "#b8a78a"], [1.02, 0.2, 0.75, "#9aa8b4"]];
  for (const [x, w, h, c] of T) c.startsWith("#c") || c.startsWith("#b") ? block(g, upx, x, 0, w, h, c) : glass(g, upx, x, 0, w, h, c);
  // domed stadium with a segmented retractable roof
  g.beginPath();
  g.moveTo(-0.62, 0.02);
  g.lineTo(-0.62, -0.32);
  g.bezierCurveTo(-0.55, -0.68, 0.18, -0.68, 0.25, -0.32);
  g.lineTo(0.25, 0.02);
  g.closePath();
  fillInk(g, upx, "#d9d6cc", 1);
  g.strokeStyle = "rgba(80,80,90,.6)";
  g.lineWidth = 0.8 / upx;
  for (const t of [-0.35, -0.12, 0.08]) {
    g.beginPath();
    g.moveTo(t, -0.6 + Math.abs(t + 0.18) * 0.4);
    g.lineTo(t, -0.32);
    g.stroke();
  }
  rect(g, -0.62, -0.32, 0.87, 0.34);
  fillInk(g, upx, "#bdb6a6", 0.8);
  // the tower: tapering shaft, pod, upper pod and antenna
  const tx = 0.05;
  poly(g, [[tx - 0.11, 0], [tx - 0.035, -1.95], [tx + 0.035, -1.95], [tx + 0.11, 0]]);
  fillInk(g, upx, "#e6e0d2", 1);
  poly(g, [[tx, 0], [tx + 0.11, 0], [tx + 0.035, -1.95], [tx, -1.95]]);
  g.fillStyle = "rgba(0,0,0,.15)";
  g.fill();
  // main pod
  g.beginPath();
  g.ellipse(tx, -1.88, 0.2, 0.07, 0, 0, TAU);
  fillInk(g, upx, "#cfc7b4", 0.9);
  rect(g, tx - 0.17, -2.02, 0.34, 0.12);
  fillInk(g, upx, "#8aa7bd", 0.9);
  g.beginPath();
  g.ellipse(tx, -2.04, 0.19, 0.06, 0, 0, TAU);
  fillInk(g, upx, "#e6e0d2", 0.9);
  // upper shaft + sky pod + antenna
  rect(g, tx - 0.03, -2.38, 0.06, 0.34);
  fillInk(g, upx, "#e6e0d2", 0.8);
  rect(g, tx - 0.06, -2.44, 0.12, 0.07);
  fillInk(g, upx, "#8aa7bd", 0.7);
  poly(g, [[tx - 0.018, -2.44], [tx, -2.95], [tx + 0.018, -2.44]]);
  fillInk(g, upx, "#c9473a", 0.7);
  // red light
  g.fillStyle = "#ff5a3a";
  g.beginPath();
  g.arc(tx, -2.95, 0.025, 0, TAU);
  g.fill();
}

function paintMississauga(g, upx) {
  pad(g, upx, 1.05, "#9aa866");
  // civic square: low building with a clock tower and a small cylinder (stylised, unnamed)
  block(g, upx, -0.95, 0, 0.55, 0.3, "#d8ccb0", { roof: "#a8443a" });
  rect(g, -0.62, -0.75, 0.14, 0.45);
  fillInk(g, upx, "#e8dcc0", 0.8);
  g.beginPath();
  g.arc(-0.55, -0.62, 0.05, 0, TAU);
  fillInk(g, upx, "#f8f2de", 0.6);
  poly(g, [[-0.64, -0.75], [-0.55, -0.88], [-0.46, -0.75]]);
  fillInk(g, upx, "#4e6f6a", 0.7);
  // two twisting towers: stacked elliptical floor plates rotated a little each level
  const twist = (cx, h, w0, phase) => {
    const n = Math.round(h / 0.065);
    for (let k = 0; k < n; k++) {
      const y = -k * 0.065;
      const t = k / n;
      const ww = w0 * (0.86 + 0.14 * Math.sin(t * Math.PI * 1.6 + phase));
      const off = 0.05 * Math.sin(t * Math.PI * 2 + phase);
      g.beginPath();
      g.ellipse(cx + off, y - 0.03, ww, 0.04, 0, 0, TAU);
      g.fillStyle = k % 2 ? "#e9ecef" : "#c5d3de";
      g.fill();
      g.lineWidth = 0.6 / upx;
      g.strokeStyle = "rgba(40,40,50,.55)";
      g.stroke();
    }
    g.beginPath();
    g.ellipse(cx + 0.05 * Math.sin(Math.PI * 2 + phase), -h - 0.02, w0 * 0.9, 0.04, 0, 0, TAU);
    fillInk(g, upx, "#f4f6f8", 0.8);
  };
  twist(0.05, 2.0, 0.17, 0);
  twist(0.55, 1.7, 0.16, 1.4);
  glass(g, upx, 0.85, 0, 0.22, 0.8, "#7aa0b8");
}

function paintVancouver(g, upx) {
  // North Shore peaks behind
  range(g, upx, [[-1.0, 1.45, 0.65], [-0.2, 1.75, 0.7], [0.75, 1.35, 0.7]], -0.25, "#6f8a7a");
  for (let k = 0; k < 9; k++) pine(g, upx, -1.3 + k * 0.3, -0.25, 0.22, "#2f5a3a");
  pad(g, upx, 1.4, "#86a35e");
  waterFront(g, upx, -0.02, 1.4, 0.3, "#3a7fae");
  // suspension bridge on the left
  g.strokeStyle = "#3d6b4a";
  g.lineWidth = Math.max(1.4 / upx, 0.035);
  for (const x of [-1.3, -0.85]) {
    g.beginPath();
    g.moveTo(x, 0.05);
    g.lineTo(x, -0.62);
    g.stroke();
  }
  g.beginPath();
  g.moveTo(-1.55, -0.1);
  g.quadraticCurveTo(-1.43, -0.6, -1.3, -0.6);
  g.quadraticCurveTo(-1.08, -0.05, -0.85, -0.6);
  g.quadraticCurveTo(-0.7, -0.4, -0.6, -0.12);
  g.lineWidth = 1 / upx;
  g.stroke();
  rect(g, -1.55, -0.12, 0.95, 0.04);
  fillInk(g, upx, "#3d6b4a", 0.6);
  // glass towers
  const T = [[-0.45, 0.2, 1.25, "#6fb0c8"], [-0.2, 0.22, 1.6, "#5a9ec0"], [0.08, 0.18, 1.35, "#8cc2d4"], [0.3, 0.22, 1.05, "#6aa8c2"], [0.55, 0.18, 1.3, "#4f8fb6"]];
  for (const [x, w, h, c] of T) glass(g, upx, x, -0.04, w, h, c);
  // white sail-roofed pavilion on the water
  rect(g, 0.55, -0.06, 0.85, 0.1);
  fillInk(g, upx, "#cfcabc", 0.8);
  for (let k = 0; k < 5; k++) {
    const x = 0.62 + k * 0.17;
    poly(g, [[x - 0.09, -0.06], [x, -0.42 + (k % 2) * 0.05], [x + 0.09, -0.06]]);
    fillInk(g, upx, "#fbfaf4", 0.8);
    g.beginPath();
    g.moveTo(x, -0.42 + (k % 2) * 0.05);
    g.lineTo(x, -0.06);
    ink(g, upx, 0.5, "rgba(90,90,100,.6)");
  }
}

function paintMontreal(g, upx) {
  // the mountain with a cross
  g.beginPath();
  g.moveTo(-1.5, 0);
  g.bezierCurveTo(-1.3, -0.95, -0.3, -1.05, 0.0, -0.1);
  g.closePath();
  fillInk(g, upx, "#5e8a45", 0.9);
  for (let k = 0; k < 6; k++) tree(g, upx, -1.25 + k * 0.2, -0.1 - Math.sin((k / 5) * Math.PI) * 0.55, 0.08, "#4a7a38");
  g.strokeStyle = "#f4ecd8";
  g.lineWidth = Math.max(1.2 / upx, 0.03);
  g.beginPath();
  g.moveTo(-0.72, -0.82); g.lineTo(-0.72, -1.2);
  g.moveTo(-0.8, -1.08); g.lineTo(-0.64, -1.08);
  g.stroke();
  pad(g, upx, 1.4, "#95a462");
  waterFront(g, upx, 0.14, 1.4, 0.3);
  // basilica with twin towers and a dome
  block(g, upx, -0.95, 0, 0.4, 0.42, "#c7b49a", { win: null });
  for (const x of [-0.95, -0.66]) {
    rect(g, x, -0.68, 0.11, 0.68);
    fillInk(g, upx, "#bca78a", 0.8);
    poly(g, [[x, -0.68], [x + 0.055, -0.85], [x + 0.11, -0.68]]);
    fillInk(g, upx, "#5d7a6e", 0.7);
  }
  dome(g, upx, -0.6, -0.42, 0.17, "#6f9a88", { drum: 0.08 });
  // stacked-cube housing
  const cubes = [[-0.3, 0], [-0.15, 0], [-0.22, -0.14], [-0.05, -0.14], [-0.3, -0.28], [-0.12, -0.28], [-0.2, -0.42]];
  for (const [x, y] of cubes) block(g, upx, x, y, 0.15, 0.14, "#d8d0c0", { side: 0.05, rows: 1 });
  // geodesic sphere
  g.beginPath();
  g.arc(0.25, -0.24, 0.24, 0, TAU);
  fillInk(g, upx, "rgba(210,225,235,.9)", 0.9);
  g.save();
  g.clip();
  g.strokeStyle = "rgba(60,70,80,.55)";
  g.lineWidth = 0.6 / upx;
  for (let k = -3; k <= 3; k++) {
    g.beginPath(); g.moveTo(0.25 + k * 0.08 - 0.3, -0.5); g.lineTo(0.25 + k * 0.08 + 0.3, 0.05); g.stroke();
    g.beginPath(); g.moveTo(0.25 + k * 0.08 + 0.3, -0.5); g.lineTo(0.25 + k * 0.08 - 0.3, 0.05); g.stroke();
  }
  g.restore();
  // stadium bowl + inclined tower with the cable
  g.beginPath();
  g.moveTo(0.5, 0);
  g.bezierCurveTo(0.55, -0.4, 1.3, -0.4, 1.38, 0);
  g.closePath();
  fillInk(g, upx, "#e4ded0", 1);
  g.strokeStyle = "rgba(80,80,90,.5)";
  g.lineWidth = 0.7 / upx;
  for (let k = 1; k < 5; k++) { g.beginPath(); g.moveTo(0.5 + k * 0.18, -0.02); g.lineTo(0.6 + k * 0.14, -0.27); g.stroke(); }
  poly(g, [[0.58, 0], [0.74, 0], [0.62, -1.55], [0.48, -1.5]]);
  fillInk(g, upx, "#ece6d6", 1);
  poly(g, [[0.66, 0], [0.74, 0], [0.62, -1.55], [0.56, -1.53]]);
  g.fillStyle = "rgba(0,0,0,.13)";
  g.fill();
  g.beginPath();
  g.moveTo(0.6, -1.5);
  g.quadraticCurveTo(0.95, -0.9, 1.0, -0.3);
  ink(g, upx, 0.9, "rgba(60,60,70,.8)");
  rect(g, 0.47, -1.6, 0.17, 0.1);
  fillInk(g, upx, "#8aa7bd", 0.7);
}

function paintQuebec(g, upx) {
  // cliff
  poly(g, [[-1.45, 0.05], [-1.4, -0.55], [0.95, -0.6], [1.15, -0.2], [1.45, 0.05]]);
  fillInk(g, upx, "#8b7a62", 1);
  g.fillStyle = "rgba(0,0,0,.18)";
  for (let k = 0; k < 7; k++) g.fillRect(-1.3 + k * 0.38, -0.5, 0.05, 0.45);
  pad(g, upx, 1.45, "#8a9f5a", 0.22);
  waterFront(g, upx, -0.03, 1.45, 0.22, "#3d7fae");
  // walls with crenellations along the cliff top
  rect(g, -1.4, -0.7, 2.35, 0.12);
  fillInk(g, upx, "#bfae8e", 0.8);
  g.fillStyle = "#bfae8e";
  for (let x = -1.38; x < 0.92; x += 0.14) {
    rect(g, x, -0.76, 0.07, 0.07);
    fillInk(g, upx, "#bfae8e", 0.6);
  }
  // the château: brick body with steep green copper roofs, turrets and a central tower
  const roof = "#5f9a84";
  const steep = (x, y, w, h, hr) => {
    block(g, upx, x, y, w, h, "#b4674a", { side: 0.06, roof: null, win: "rgba(255,236,180,.8)" });
    poly(g, [[x - 0.02, y - h], [x + w * 0.15, y - h - hr], [x + w * 0.85, y - h - hr], [x + w + 0.02, y - h]]);
    fillInk(g, upx, roof, 0.8);
    g.fillStyle = "rgba(255,255,255,.2)";
    g.fillRect(x + w * 0.16, y - h - hr * 0.98, w * 0.2, hr * 0.9);
  };
  steep(-0.95, -0.7, 0.5, 0.45, 0.25);
  steep(0.15, -0.7, 0.55, 0.4, 0.25);
  steep(-0.45, -0.7, 0.6, 0.75, 0.32);
  // central tower with a pointed copper spire
  rect(g, -0.25, -1.95, 0.22, 0.55);
  fillInk(g, upx, "#b4674a", 0.9);
  poly(g, [[-0.29, -1.95], [-0.14, -2.55], [0.01, -1.95]]);
  fillInk(g, upx, roof, 0.9);
  // corner turrets with cone roofs
  for (const [x, h] of [[-1.0, 0.55], [0.67, 0.5], [-0.5, 0.85], [0.1, 0.85]]) {
    rect(g, x - 0.05, -0.7 - h, 0.1, h);
    fillInk(g, upx, "#a85e43", 0.7);
    poly(g, [[x - 0.07, -0.7 - h], [x, -0.7 - h - 0.25], [x + 0.07, -0.7 - h]]);
    fillInk(g, upx, roof, 0.7);
  }
}

function paintOttawa(g, upx) {
  pad(g, upx, 1.4, "#88a85a");
  // the canal in front
  g.save();
  g.beginPath();
  g.ellipse(0, 0.04, 1.4, 0.3, 0, 0, TAU);
  g.clip();
  poly(g, [[-0.25, 0.04], [0.25, 0.04], [0.7, 0.4], [-0.7, 0.4]]);
  g.fillStyle = "#4a8ab5";
  g.fill();
  g.strokeStyle = "#c6b694";
  g.lineWidth = 1.4 / upx;
  g.stroke();
  g.restore();
  // Gothic block: long body with pointed windows and a steep copper roof
  const stone = "#d6c7a2", roof = "#5f9a84";
  const wing = (x, w, h) => {
    rect(g, x, -h, w, h);
    fillInk(g, upx, stone, 0.9);
    poly(g, [[x - 0.02, -h], [x + 0.05, -h - 0.16], [x + w - 0.05, -h - 0.16], [x + w + 0.02, -h]]);
    fillInk(g, upx, roof, 0.8);
    g.fillStyle = "rgba(70,60,50,.55)";
    for (let xx = x + 0.06; xx < x + w - 0.04; xx += 0.09) {
      g.beginPath();
      g.moveTo(xx, -0.06); g.lineTo(xx, -h + 0.14); g.lineTo(xx + 0.025, -h + 0.08); g.lineTo(xx + 0.05, -h + 0.14); g.lineTo(xx + 0.05, -0.06);
      g.fill();
    }
    for (const xx of [x, x + w]) {
      poly(g, [[xx - 0.03, -h], [xx, -h - 0.26], [xx + 0.03, -h]]);
      fillInk(g, upx, roof, 0.6);
    }
  };
  wing(-1.2, 0.95, 0.42);
  wing(0.25, 0.95, 0.42);
  // central clock tower
  const tx = 0, tw = 0.36;
  rect(g, tx - tw / 2, -1.45, tw, 1.45);
  fillInk(g, upx, stone, 1);
  g.fillStyle = "rgba(0,0,0,.12)";
  g.fillRect(tx + tw * 0.15, -1.45, tw * 0.35, 1.45);
  g.fillStyle = "rgba(70,60,50,.55)";
  for (const y of [-0.3, -0.62, -0.94]) {
    g.beginPath();
    g.moveTo(tx - 0.06, y); g.lineTo(tx - 0.06, y - 0.16); g.lineTo(tx, y - 0.22); g.lineTo(tx + 0.06, y - 0.16); g.lineTo(tx + 0.06, y);
    g.fill();
  }
  g.beginPath();
  g.arc(tx, -1.2, 0.1, 0, TAU);
  fillInk(g, upx, "#f8f0d8", 0.8);
  g.beginPath();
  g.moveTo(tx, -1.2); g.lineTo(tx, -1.27); g.moveTo(tx, -1.2); g.lineTo(tx + 0.05, -1.2);
  ink(g, upx, 0.7);
  // copper spire with corner pinnacles
  poly(g, [[tx - tw / 2 - 0.02, -1.45], [tx, -2.35], [tx + tw / 2 + 0.02, -1.45]]);
  fillInk(g, upx, roof, 1);
  for (const x of [tx - tw / 2, tx + tw / 2]) {
    poly(g, [[x - 0.035, -1.45], [x, -1.72], [x + 0.035, -1.45]]);
    fillInk(g, upx, roof, 0.6);
  }
  g.beginPath();
  g.moveTo(tx, -2.35); g.lineTo(tx, -2.6);
  ink(g, upx, 1);
  g.fillStyle = "#c8352a";
  g.fillRect(tx, -2.6, 0.14, 0.08);
}

function paintCalgary(g, upx) {
  range(g, upx, [[-1.15, 1.25, 0.5], [-0.55, 1.65, 0.55], [0.15, 1.35, 0.5], [0.75, 1.8, 0.55], [1.25, 1.2, 0.45]], -0.2, "#8a93a6");
  pad(g, upx, 1.4, "#b6b56e");
  // the Bow-ish river
  g.beginPath();
  g.moveTo(-1.35, 0.12);
  g.quadraticCurveTo(0, -0.02, 1.35, 0.18);
  g.lineWidth = 0.07;
  g.strokeStyle = "#4a8ab5";
  g.stroke();
  const T = [[-0.95, 0.2, 0.9, "#8aa2b4"], [-0.72, 0.22, 1.25, "#5d86a6"], [0.15, 0.2, 1.1, "#6d92b0"], [0.38, 0.24, 1.45, "#4f7a9e"], [0.65, 0.18, 0.85, "#b4a78a"]];
  for (const [x, w, h, c] of T) glass(g, upx, x, 0, w, h, c);
  // saddle-roofed arena
  g.beginPath();
  g.moveTo(0.6, 0);
  g.lineTo(0.6, -0.22);
  g.quadraticCurveTo(0.75, -0.48, 0.95, -0.36);
  g.quadraticCurveTo(1.15, -0.24, 1.32, -0.48);
  g.lineTo(1.32, 0);
  g.closePath();
  fillInk(g, upx, "#d6d0c2", 1);
  g.beginPath();
  g.moveTo(0.6, -0.22);
  g.quadraticCurveTo(0.75, -0.48, 0.95, -0.36);
  g.quadraticCurveTo(1.15, -0.24, 1.32, -0.48);
  g.lineWidth = 2 / upx;
  g.strokeStyle = "#8b4a3a";
  g.stroke();
  // observation tower: slim shaft, flared pod, beacon
  const tx = -0.3;
  poly(g, [[tx - 0.08, 0], [tx - 0.05, -1.75], [tx + 0.05, -1.75], [tx + 0.08, 0]]);
  fillInk(g, upx, "#d9d0bc", 1);
  poly(g, [[tx, 0], [tx + 0.08, 0], [tx + 0.05, -1.75], [tx, -1.75]]);
  g.fillStyle = "rgba(0,0,0,.14)";
  g.fill();
  poly(g, [[tx - 0.06, -1.72], [tx - 0.2, -1.88], [tx - 0.2, -1.98], [tx + 0.2, -1.98], [tx + 0.2, -1.88], [tx + 0.06, -1.72]]);
  fillInk(g, upx, "#c84a34", 0.9);
  rect(g, tx - 0.19, -1.97, 0.38, 0.06);
  fillInk(g, upx, "#8ab0c8", 0.6);
  poly(g, [[tx - 0.12, -1.98], [tx, -2.1], [tx + 0.12, -1.98]]);
  fillInk(g, upx, "#d9d0bc", 0.8);
  g.beginPath();
  g.moveTo(tx, -2.1); g.lineTo(tx, -2.32);
  ink(g, upx, 1);
  g.fillStyle = "#ffcf5a";
  g.beginPath();
  g.arc(tx, -2.33, 0.03, 0, TAU);
  g.fill();
}

function paintEdmonton(g, upx) {
  pad(g, upx, 1.4, "#9fae66");
  // river valley in front
  g.beginPath();
  g.moveTo(-1.35, 0.18);
  g.bezierCurveTo(-0.4, -0.02, 0.4, 0.3, 1.35, 0.1);
  g.lineWidth = 0.08;
  g.strokeStyle = "#4a86ad";
  g.stroke();
  for (let k = 0; k < 5; k++) tree(g, upx, -1.15 + k * 0.5, 0.0, 0.07, "#567f3e");
  // skyline
  for (const [x, w, h, c] of [[0.55, 0.2, 1.05, "#6d92b0"], [0.8, 0.22, 1.35, "#55809f"], [1.05, 0.18, 0.85, "#b4a78a"]]) glass(g, upx, x, -0.05, w, h, c);
  // domed legislature on a terrace
  rect(g, -1.15, -0.12, 1.05, 0.12);
  fillInk(g, upx, "#c9bc9c", 0.7);
  block(g, upx, -1.05, -0.12, 0.85, 0.36, "#d8c8a6", { win: "rgba(90,70,40,.45)", side: 0.06 });
  g.fillStyle = "#efe4c6";
  for (let k = 0; k < 6; k++) g.fillRect(-0.85 + k * 0.08, -0.46, 0.03, 0.3);
  poly(g, [[-0.9, -0.48], [-0.62, -0.62], [-0.34, -0.48]]);
  fillInk(g, upx, "#d8c8a6", 0.8);
  dome(g, upx, -0.62, -0.62, 0.2, "#6f9a88", { drum: 0.14 });
  // glass pyramids
  const pyr = (x, s) => {
    poly(g, [[x - s, 0.02], [x, -s * 1.1], [x + s, 0.02]]);
    fillInk(g, upx, "#a9d0dc", 0.9);
    poly(g, [[x, -s * 1.1], [x + s, 0.02], [x + s * 0.15, 0.02]]);
    g.fillStyle = "rgba(20,60,80,.22)";
    g.fill();
    g.strokeStyle = "rgba(255,255,255,.55)";
    g.lineWidth = 0.6 / upx;
    for (let t = 0.3; t < 1; t += 0.3) {
      g.beginPath(); g.moveTo(x - s * t, 0.02 - s * 1.1 * (1 - t)); g.lineTo(x + s * t, 0.02 - s * 1.1 * (1 - t)); g.stroke();
    }
  };
  pyr(0.05, 0.3); pyr(0.4, 0.22); pyr(-0.15 + 0.85, 0.12);
}

function paintWinnipeg(g, upx) {
  pad(g, upx, 1.4, "#b9b46a");
  // two rivers meeting
  g.lineWidth = 0.07;
  g.strokeStyle = "#5a8fb0";
  g.beginPath(); g.moveTo(-1.35, 0.1); g.quadraticCurveTo(0, 0.02, 0.4, 0.15); g.stroke();
  g.beginPath(); g.moveTo(0.4, 0.15); g.quadraticCurveTo(0.8, 0.0, 1.3, 0.25); g.stroke();
  // legislature: neoclassical block, dome and a small golden figure on top
  block(g, upx, -1.2, 0, 0.9, 0.38, "#dccdaa", { win: "rgba(90,70,40,.45)", side: 0.06 });
  poly(g, [[-1.0, -0.38], [-0.75, -0.52], [-0.5, -0.38]]);
  fillInk(g, upx, "#dccdaa", 0.8);
  dome(g, upx, -0.75, -0.52, 0.17, "#7fa894", { drum: 0.18, lantern: false });
  const gx = -0.75, gy = -0.92;
  g.fillStyle = "#f0c64a";
  g.beginPath();
  g.arc(gx, gy - 0.14, 0.03, 0, TAU);
  g.fill();
  poly(g, [[gx - 0.03, gy], [gx - 0.02, gy - 0.11], [gx + 0.02, gy - 0.11], [gx + 0.03, gy]]);
  fillInk(g, upx, "#f0c64a", 0.6);
  g.beginPath(); g.moveTo(gx + 0.02, gy - 0.09); g.lineTo(gx + 0.07, gy - 0.2);
  ink(g, upx, 1.1, "#c8962a");
  // angular glass museum with a spiralling spire
  poly(g, [[-0.15, 0], [-0.05, -0.42], [0.45, -0.55], [0.85, -0.38], [0.95, 0]]);
  fillInk(g, upx, "#c4b49a", 1);
  poly(g, [[0.1, -0.45], [0.35, -0.95], [0.6, -0.5]]);
  fillInk(g, upx, "#a9c8d8", 0.9);
  poly(g, [[0.32, -0.92], [0.3, -1.85], [0.38, -1.95], [0.42, -0.92]]);
  fillInk(g, upx, "#b8d6e6", 0.9);
  g.strokeStyle = "rgba(255,255,255,.6)";
  g.lineWidth = 0.6 / upx;
  for (let k = 0; k < 6; k++) { g.beginPath(); g.moveTo(0.31, -1.0 - k * 0.15); g.lineTo(0.42, -1.07 - k * 0.15); g.stroke(); }
  // rings of stone (stylised) at the base
  g.beginPath();
  g.ellipse(0.4, -0.02, 0.5, 0.06, 0, Math.PI, 0);
  ink(g, upx, 1, "rgba(80,60,40,.6)");
}

function paintHalifax(g, upx) {
  // the hill
  g.beginPath();
  g.moveTo(-1.45, 0);
  g.bezierCurveTo(-1.1, -0.9, 0.5, -0.95, 0.9, 0);
  g.closePath();
  fillInk(g, upx, "#7f9e55", 0.9);
  pad(g, upx, 1.45, "#8aa35a", 0.26);
  waterFront(g, upx, -0.02, 1.45, 0.26, "#38759e");
  // star fort: pointed bastions seen at an angle
  const cx = -0.3, cy = -0.72;
  g.beginPath();
  for (let k = 0; k < 10; k++) {
    const a = (k * Math.PI) / 5 - Math.PI / 2;
    const r = k % 2 ? 0.34 : 0.55;
    const x = cx + r * Math.cos(a), y = cy + r * 0.36 * Math.sin(a);
    k ? g.lineTo(x, y) : g.moveTo(x, y);
  }
  g.closePath();
  fillInk(g, upx, "#a89a7a", 1);
  g.beginPath();
  g.ellipse(cx, cy, 0.3, 0.1, 0, 0, TAU);
  fillInk(g, upx, "#93ac64", 0.6);
  // clock tower below the fort
  rect(g, 0.15, -0.38, 0.14, 0.32);
  fillInk(g, upx, "#ece4d0", 0.8);
  poly(g, [[0.12, -0.38], [0.22, -0.55], [0.32, -0.38]]);
  fillInk(g, upx, "#8b4a3a", 0.7);
  g.beginPath(); g.arc(0.22, -0.28, 0.04, 0, TAU);
  fillInk(g, upx, "#fff", 0.5);
  // flag
  g.beginPath(); g.moveTo(cx, cy); g.lineTo(cx, cy - 0.5);
  ink(g, upx, 1);
  g.fillStyle = "#c8352a";
  g.fillRect(cx, cy - 0.5, 0.18, 0.1);
  // harbour: low waterfront and boats
  for (const [x, c] of [[0.45, "#c7b08a"], [0.7, "#a8bccb"], [0.95, "#d4c4a0"]]) block(g, upx, x, -0.04, 0.22, 0.4 + (x % 0.3), c);
  boat(g, upx, -0.6, 0.18, 0.18, "#c0412e");
  boat(g, upx, 0.4, 0.2, 0.14, "#2d5a7a");
  // a tall ship
  g.beginPath(); g.moveTo(0.95, 0.15); g.lineTo(0.95, -0.35); ink(g, upx, 0.8);
  poly(g, [[0.96, -0.32], [1.15, -0.12], [0.96, -0.08]]);
  fillInk(g, upx, "#f6f0e0", 0.6);
  boat(g, upx, 0.98, 0.18, 0.2, "#3a2c1c");
}

function paintStJohns(g, upx) {
  // Signal-hill style hill with a stone tower on the right
  g.beginPath();
  g.moveTo(0.1, 0);
  g.bezierCurveTo(0.4, -1.0, 1.2, -1.0, 1.5, 0);
  g.closePath();
  fillInk(g, upx, "#7a9658", 0.9);
  g.fillStyle = "rgba(90,80,60,.4)";
  g.fillRect(0.6, -0.55, 0.3, 0.06);
  rect(g, 0.75, -1.18, 0.24, 0.42);
  fillInk(g, upx, "#b9a888", 0.9);
  for (let k = 0; k < 3; k++) { rect(g, 0.75 + k * 0.09, -1.25, 0.06, 0.07); fillInk(g, upx, "#b9a888", 0.6); }
  rect(g, 0.92, -1.25, 0.1, 0.1);
  fillInk(g, upx, "#b9a888", 0.6);
  g.fillStyle = "#4a3a2a";
  g.fillRect(0.84, -1.0, 0.05, 0.1);
  pad(g, upx, 1.45, "#87a05a", 0.26);
  waterFront(g, upx, 0.02, 1.45, 0.26, "#35709a");
  // jelly-bean row houses climbing the slope
  const cols = ["#d9473a", "#f2b632", "#3f8fc4", "#5fb36a", "#9b5fb8", "#f08a3a", "#e8d24a", "#e46a8a", "#4ab0a8"];
  for (let row = 0; row < 3; row++)
    for (let k = 0; k < 6 - row; k++) {
      const x = -1.35 + k * 0.22 + row * 0.11, y = -row * 0.26;
      const c = cols[(k * 3 + row * 2) % cols.length];
      rect(g, x, y - 0.24, 0.2, 0.24);
      fillInk(g, upx, c, 0.7);
      rect(g, x - 0.01, y - 0.27, 0.22, 0.04);
      fillInk(g, upx, "#f6f0e2", 0.5);
      g.fillStyle = "#fbf6e6";
      g.fillRect(x + 0.03, y - 0.19, 0.05, 0.07);
      g.fillRect(x + 0.12, y - 0.19, 0.05, 0.07);
    }
  boat(g, upx, 0.2, 0.18, 0.16, "#2b4f6b");
}

function paintNiagara(g, upx) {
  pad(g, upx, 1.45, "#86a35a", 0.3);
  // the escarpment rim + horseshoe-shaped falls
  poly(g, [[-1.45, -0.4], [1.45, -0.55], [1.45, 0.05], [-1.45, 0.05]]);
  fillInk(g, upx, "#8a7a5e", 0.9);
  g.fillStyle = "rgba(0,0,0,.16)";
  for (let k = 0; k < 8; k++) g.fillRect(-1.35 + k * 0.36, -0.36, 0.05, 0.38);
  // the upper river
  poly(g, [[-1.2, -0.42], [0.6, -0.52], [0.9, -0.85], [-0.9, -0.75]]);
  fillInk(g, upx, "#3f83b3", 0.8);
  // falling water: curved curtain
  g.beginPath();
  g.moveTo(-1.0, -0.42);
  g.quadraticCurveTo(-0.2, -0.62, 0.55, -0.5);
  g.lineTo(0.55, 0.02);
  g.quadraticCurveTo(-0.2, -0.1, -1.0, 0.04);
  g.closePath();
  const gr = g.createLinearGradient(0, -0.6, 0, 0.05);
  gr.addColorStop(0, "#d8f0fb");
  gr.addColorStop(1, "#7fb8d8");
  g.fillStyle = gr;
  g.fill();
  ink(g, upx, 0.9);
  g.strokeStyle = "rgba(255,255,255,.8)";
  g.lineWidth = 0.8 / upx;
  for (let k = 0; k < 10; k++) {
    const x = -0.92 + k * 0.15;
    g.beginPath(); g.moveTo(x, -0.48 - Math.sin((k / 9) * Math.PI) * 0.1); g.lineTo(x + 0.01, -0.02); g.stroke();
  }
  // mist
  g.fillStyle = "rgba(255,255,255,.55)";
  for (let k = 0; k < 7; k++) {
    g.beginPath();
    g.arc(-0.9 + k * 0.24, 0.0 - (k % 2) * 0.06, 0.14, 0, TAU);
    g.fill();
  }
  // small tower on the bank
  rect(g, 0.95, -1.15, 0.07, 0.65);
  fillInk(g, upx, "#ddd4c0", 0.8);
  g.beginPath();
  g.ellipse(0.985, -1.18, 0.12, 0.06, 0, 0, TAU);
  fillInk(g, upx, "#e0b44a", 0.8);
  for (let k = 0; k < 4; k++) tree(g, upx, -1.3 + k * 0.12, -0.75, 0.07, "#4f7a35");
}

function paintCharlottetown(g, upx) {
  // red sandstone cliffs and a grassy top
  poly(g, [[-1.45, -0.45], [1.0, -0.6], [1.2, -0.2], [1.45, 0.05], [-1.45, 0.05]]);
  fillInk(g, upx, "#b8543a", 1);
  g.fillStyle = "rgba(255,190,150,.35)";
  for (let k = 0; k < 6; k++) g.fillRect(-1.3, -0.38 + k * 0.07, 2.4, 0.02);
  poly(g, [[-1.45, -0.45], [1.0, -0.6], [1.05, -0.68], [-1.45, -0.56]]);
  fillInk(g, upx, "#7fa64e", 0.7);
  pad(g, upx, 1.45, "#c46a48", 0.24);
  waterFront(g, upx, 0.02, 1.45, 0.24, "#3d86b2");
  lighthouse(g, upx, 0.55, -0.6, 0.95, "#c8352a");
  // small clapboard houses
  gableHouse(g, upx, -1.1, -0.5, 0.26, 0.2, "#f2ead8", "#3f6a8a");
  gableHouse(g, upx, -0.7, -0.52, 0.24, 0.2, "#e8d24a", "#7a4a3a");
  gableHouse(g, upx, -0.3, -0.54, 0.26, 0.22, "#f2ead8", "#b8432f");
  boat(g, upx, -0.4, 0.17, 0.15, "#2d5a7a");
}

function paintVictoria(g, upx) {
  range(g, upx, [[-1.0, 0.7, 0.6], [0.9, 0.6, 0.6]], -0.2, "#6f8a7a", false);
  pad(g, upx, 1.45, "#7fa45a");
  waterFront(g, upx, 0.02, 1.45, 0.3, "#3a7fae");
  // legislature: long facade, central green dome, end turrets
  block(g, upx, -1.2, -0.02, 1.9, 0.38, "#d9ccb0", { win: "rgba(90,70,40,.45)", side: 0.06 });
  for (const x of [-1.15, 0.6]) dome(g, upx, x, -0.4, 0.09, "#6f9a88", { drum: 0.1, lantern: false });
  poly(g, [[-0.5, -0.4], [-0.25, -0.58], [0.0, -0.4]]);
  fillInk(g, upx, "#d9ccb0", 0.8);
  dome(g, upx, -0.25, -0.58, 0.26, "#6f9a88", { drum: 0.18 });
  g.fillStyle = "#f0c64a";
  g.beginPath();
  g.arc(-0.25, -1.27, 0.035, 0, TAU);
  g.fill();
  // harbour boats & a seaplane
  boat(g, upx, 0.9, 0.2, 0.18, "#f2ead8", "#3f6a8a");
  boat(g, upx, -0.8, 0.22, 0.14, "#b8432f");
  rect(g, 0.25, 0.12, 0.34, 0.05);
  fillInk(g, upx, "#f6f0e0", 0.6);
  rect(g, 0.36, 0.08, 0.04, 0.04);
  fillInk(g, upx, "#c8352a", 0.5);
}

function grainElevator(g, upx, x, y, h, col = "#b8432f") {
  const w = h * 0.38;
  rect(g, x, y - h, w, h);
  fillInk(g, upx, col, 0.9);
  g.fillStyle = "rgba(0,0,0,.18)";
  g.fillRect(x + w * 0.6, y - h, w * 0.4, h);
  // head house + pitched roof
  rect(g, x + w * 0.15, y - h - h * 0.22, w * 0.7, h * 0.22);
  fillInk(g, upx, col, 0.8);
  poly(g, [[x + w * 0.1, y - h - h * 0.22], [x + w * 0.5, y - h - h * 0.34], [x + w * 0.9, y - h - h * 0.22]]);
  fillInk(g, upx, "#6a6a6a", 0.7);
  poly(g, [[x - 0.02, y - h], [x + w / 2, y - h - h * 0.12], [x + w + 0.02, y - h]]);
  fillInk(g, upx, "#6a6a6a", 0.7);
  // annex + spout
  rect(g, x + w, y - h * 0.45, w * 0.55, h * 0.45);
  fillInk(g, upx, shadeCol(col.startsWith("#") ? col : "#b8432f", -0.1), 0.7);
  g.fillStyle = "rgba(255,240,200,.9)";
  g.fillRect(x + w * 0.2, y - h * 0.72, w * 0.6, h * 0.08);
}

function prairieCity(g, upx, { dome: withDome }) {
  pad(g, upx, 1.45, "#c4b85e");
  // river with a couple of bridges
  g.beginPath();
  g.moveTo(-1.35, 0.15);
  g.bezierCurveTo(-0.4, -0.02, 0.5, 0.28, 1.35, 0.08);
  g.lineWidth = 0.09;
  g.strokeStyle = "#4f8ab0";
  g.stroke();
  for (const x of [-0.6, 0.55]) {
    g.beginPath();
    g.moveTo(x - 0.14, 0.16); g.quadraticCurveTo(x, 0.02, x + 0.14, 0.16);
    g.lineWidth = 1.6 / upx;
    g.strokeStyle = "#5a4a3a";
    g.stroke();
    g.fillStyle = "#d8ccb0";
    g.fillRect(x - 0.16, 0.06, 0.32, 0.03);
  }
  grainElevator(g, upx, -1.25, -0.05, 0.85, "#b8432f");
  grainElevator(g, upx, -0.85, -0.05, 0.7, "#d6a440");
  if (withDome) {
    // stone legislature with a dome
    block(g, upx, 0.15, -0.05, 0.85, 0.3, "#d8c8a6", { win: "rgba(90,70,40,.45)", side: 0.06 });
    dome(g, upx, 0.58, -0.35, 0.16, "#6f9a88", { drum: 0.2 });
  } else {
    // châteauesque hotel by the river
    block(g, upx, 0.2, -0.05, 0.55, 0.55, "#c9b590", { side: 0.06 });
    poly(g, [[0.18, -0.6], [0.3, -0.85], [0.65, -0.85], [0.77, -0.6]]);
    fillInk(g, upx, "#5f9a84", 0.8);
  }
  for (const [x, h, c] of [[-0.3, 0.75, "#7a98b2"], [-0.05, 0.95, "#8aa2b4"], [1.05, 0.6, "#b4a78a"]]) glass(g, upx, x, -0.05, 0.2, h, c);
}
const paintSaskatoon = (g, upx) => prairieCity(g, upx, { dome: false });
const paintRegina = (g, upx) => prairieCity(g, upx, { dome: true });

function paintWhitehorse(g, upx) {
  range(g, upx, [[-0.9, 0.85, 0.6], [0.2, 1.05, 0.6], [1.1, 0.8, 0.5]], -0.15, "#7f8a7c");
  for (let k = 0; k < 10; k++) pine(g, upx, -1.35 + k * 0.3, -0.12, 0.28);
  pad(g, upx, 1.45, "#7a9a5a");
  waterFront(g, upx, -0.05, 1.45, 0.3, "#4a90a8");
  // sternwheeler: white decks, red paddle wheel, tall stack
  const x = -0.4, y = 0.14;
  poly(g, [[x - 0.85, y - 0.05], [x + 0.75, y - 0.05], [x + 0.65, y + 0.06], [x - 0.8, y + 0.06]]);
  fillInk(g, upx, "#f4efe2", 0.9);
  rect(g, x - 0.75, y - 0.25, 1.3, 0.2);
  fillInk(g, upx, "#f4efe2", 0.8);
  rect(g, x - 0.55, y - 0.42, 0.9, 0.17);
  fillInk(g, upx, "#f4efe2", 0.8);
  rect(g, x - 0.2, y - 0.56, 0.3, 0.14);
  fillInk(g, upx, "#f4efe2", 0.7);
  g.fillStyle = "#3a2c1c";
  for (let k = 0; k < 10; k++) g.fillRect(x - 0.7 + k * 0.12, y - 0.19, 0.06, 0.06);
  for (let k = 0; k < 7; k++) g.fillRect(x - 0.5 + k * 0.12, y - 0.37, 0.06, 0.06);
  rect(g, x + 0.2, y - 0.95, 0.07, 0.53);
  fillInk(g, upx, "#2a2420", 0.7);
  rect(g, x - 1.0, y - 0.28, 0.16, 0.3);
  fillInk(g, upx, "#c8352a", 0.8);
  g.strokeStyle = "rgba(60,20,10,.7)";
  g.lineWidth = 0.6 / upx;
  for (let k = 1; k < 4; k++) { g.beginPath(); g.moveTo(x - 1.0 + k * 0.04, y - 0.28); g.lineTo(x - 1.0 + k * 0.04, y + 0.02); g.stroke(); }
  // log cabins
  gableHouse(g, upx, 0.75, -0.02, 0.28, 0.2, "#8a5a36", "#5a4030");
  gableHouse(g, upx, 1.1, 0.0, 0.22, 0.18, "#9a6a44", "#5a4030");
}

function paintYellowknife(g, upx) {
  // bare Shield rock outcrop
  g.beginPath();
  g.moveTo(-1.45, 0);
  g.bezierCurveTo(-1.2, -0.7, -0.2, -0.85, 0.3, -0.2);
  g.lineTo(0.5, 0);
  g.closePath();
  fillInk(g, upx, "#9a8f84", 1);
  g.fillStyle = "rgba(255,255,255,.18)";
  g.beginPath(); g.ellipse(-0.8, -0.5, 0.35, 0.08, -0.2, 0, TAU); g.fill();
  g.fillStyle = "rgba(0,0,0,.15)";
  g.beginPath(); g.ellipse(-0.2, -0.25, 0.3, 0.06, 0.3, 0, TAU); g.fill();
  for (let k = 0; k < 4; k++) pine(g, upx, -1.3 + k * 0.18, -0.15 - k * 0.05, 0.3);
  pad(g, upx, 1.45, "#7f9a6a", 0.28);
  waterFront(g, upx, -0.05, 1.45, 0.28, "#3d7fa8");
  // colourful houseboats + small houses on the rock
  gableHouse(g, upx, -0.95, -0.55, 0.22, 0.16, "#e8d24a", "#4a3a2a");
  gableHouse(g, upx, -0.6, -0.62, 0.22, 0.16, "#3f8fc4", "#4a3a2a");
  rect(g, 0.6, 0.0, 0.3, 0.08); fillInk(g, upx, "#6a5a4a", 0.6);
  gableHouse(g, upx, 0.63, 0.0, 0.24, 0.18, "#d9473a", "#3a2c1c");
  // bush planes on floats
  const plane = (x, y, s, body) => {
    rect(g, x - s * 0.5, y + s * 0.18, s * 1.0, s * 0.06);
    fillInk(g, upx, "#d8d0c0", 0.6);
    g.beginPath(); g.moveTo(x - s * 0.3, y + s * 0.18); g.lineTo(x - s * 0.25, y + s * 0.06);
    g.moveTo(x + s * 0.25, y + s * 0.18); g.lineTo(x + s * 0.2, y + s * 0.06);
    ink(g, upx, 0.7);
    poly(g, [[x - s * 0.55, y], [x + s * 0.4, y - s * 0.05], [x + s * 0.5, y + s * 0.06], [x - s * 0.45, y + s * 0.08]]);
    fillInk(g, upx, body, 0.8);
    poly(g, [[x - s * 0.55, y], [x - s * 0.65, y - s * 0.22], [x - s * 0.45, y - s * 0.02]]);
    fillInk(g, upx, body, 0.7);
    rect(g, x - s * 0.35, y - s * 0.12, s * 0.75, s * 0.06);
    fillInk(g, upx, shadeCol(body, -0.2), 0.7);
    g.beginPath(); g.moveTo(x + s * 0.52, y - s * 0.1); g.lineTo(x + s * 0.52, y + s * 0.12);
    ink(g, upx, 1);
  };
  plane(0.1, 0.05, 0.55, "#e8b830");
  plane(1.05, 0.12, 0.45, "#c8352a");
}

function paintIqaluit(g, upx) {
  pad(g, upx, 1.45, "#c9c4b4", 0.28);
  waterFront(g, upx, 0.06, 1.45, 0.28, "#5a8fb0");
  // ice floes
  g.fillStyle = "#f4f8fa";
  for (const [x, y, r] of [[-0.9, 0.2, 0.12], [0.3, 0.24, 0.09], [0.9, 0.18, 0.14]]) {
    g.beginPath(); g.ellipse(x, y, r, r * 0.35, 0, 0, TAU); g.fill();
  }
  // snow-dusted hills
  g.beginPath();
  g.moveTo(-1.45, -0.05);
  g.bezierCurveTo(-1.0, -0.6, -0.2, -0.5, 0.3, -0.25);
  g.bezierCurveTo(0.7, -0.55, 1.2, -0.5, 1.45, -0.05);
  g.closePath();
  fillInk(g, upx, "#e8ecef", 0.9);
  // Arctic buildings: boxy, colourful, on stilts; a curved-roof church-like hall (unnamed)
  const stilt = (x, w, h, c, y = -0.05) => {
    g.strokeStyle = "#3a2c1c";
    g.lineWidth = 0.8 / upx;
    for (const xx of [x + 0.03, x + w - 0.03]) { g.beginPath(); g.moveTo(xx, y); g.lineTo(xx, y - 0.06); g.stroke(); }
    block(g, upx, x, y - 0.06, w, h, c, { side: 0.05, rows: 1 });
  };
  stilt(-1.2, 0.3, 0.18, "#c8352a");
  stilt(-0.85, 0.26, 0.2, "#3f8fc4");
  stilt(0.3, 0.34, 0.18, "#e8b830");
  stilt(0.75, 0.3, 0.22, "#5fa36a");
  g.beginPath();
  g.moveTo(-0.5, -0.05);
  g.lineTo(-0.5, -0.3);
  g.bezierCurveTo(-0.45, -0.62, -0.05, -0.62, 0.0, -0.3);
  g.lineTo(0.0, -0.05);
  g.closePath();
  fillInk(g, upx, "#f4f2ec", 1);
  // an understated inuksuk on the rise (a neutral stone landmark)
  const ix = 1.15, iy = -0.32;
  g.fillStyle = "#8a8478";
  const st = (x, y, w, h) => { rect(g, ix + x, iy + y, w, h); fillInk(g, upx, "#8f897c", 0.7); };
  st(-0.08, -0.12, 0.05, 0.12); st(0.03, -0.12, 0.05, 0.12);
  st(-0.1, -0.17, 0.2, 0.05);
  st(-0.05, -0.27, 0.1, 0.1);
  st(-0.16, -0.31, 0.32, 0.04);
  st(-0.04, -0.39, 0.08, 0.08);
}

function paintOakville(g, upx) {
  pad(g, upx, 1.4, "#8fae5e");
  waterFront(g, upx, 0.06, 1.4, 0.3, "#4389b8");
  // harbour: a little pier, sailboats and the lighthouse at the creek mouth
  rect(g, 0.5, 0.02, 0.8, 0.05);
  fillInk(g, upx, "#a88a62", 0.6);
  lighthouse(g, upx, 1.15, 0.02, 0.62, "#c8352a");
  const sail = (x, y, s) => {
    boat(g, upx, x, y, s * 0.5, "#f6f0e0", "#f6f0e0");
    g.beginPath(); g.moveTo(x, y - 0.05); g.lineTo(x, y - s * 1.3); ink(g, upx, 0.7);
    poly(g, [[x + 0.01, y - s * 1.25], [x + s * 0.55, y - 0.08], [x + 0.01, y - 0.08]]);
    fillInk(g, upx, "#fbfaf4", 0.6);
    poly(g, [[x - 0.01, y - s * 1.05], [x - s * 0.35, y - 0.08], [x - 0.01, y - 0.08]]);
    fillInk(g, upx, "#e6eef2", 0.5);
  };
  sail(0.55, 0.22, 0.32);
  sail(0.15, 0.25, 0.26);
  sail(-0.5, 0.24, 0.22);
  // shade trees behind
  for (let k = 0; k < 7; k++) tree(g, upx, -1.25 + k * 0.33, -0.55, 0.13, k % 3 === 1 ? "#c0522e" : "#4f7a35");
  // Victorian main street: brick storefronts with awnings and cornices
  const shop = (x, w, h, brick, awn, trim = "#efe4c6") => {
    rect(g, x, -h, w, h);
    fillInk(g, upx, brick, 0.8);
    rect(g, x - 0.01, -h - 0.04, w + 0.02, 0.05);
    fillInk(g, upx, trim, 0.6);
    g.fillStyle = "rgba(255,240,190,.85)";
    const n = Math.max(2, Math.round(w / 0.09));
    for (let k = 0; k < n; k++) g.fillRect(x + (w / n) * (k + 0.25), -h + 0.06, (w / n) * 0.5, 0.08);
    // shop window + striped awning
    g.fillStyle = "#a9d0dc";
    g.fillRect(x + 0.03, -0.13, w - 0.06, 0.1);
    poly(g, [[x, -0.15], [x + w, -0.15], [x + w + 0.02, -0.08], [x - 0.02, -0.08]]);
    fillInk(g, upx, awn, 0.6);
    g.fillStyle = "rgba(255,255,255,.75)";
    for (let k = 0; k < 4; k++) g.fillRect(x + (w / 4) * k + w / 16, -0.15, w / 16, 0.07);
  };
  shop(-1.15, 0.28, 0.42, "#a8503a", "#2f6a4a");
  shop(-0.85, 0.24, 0.5, "#b86a46", "#a83a2e");
  shop(-0.59, 0.3, 0.38, "#9a4a36", "#2d5a7a", "#f6e8c8");
  shop(-0.27, 0.24, 0.46, "#c27a50", "#6a3a6a");
  // a little church steeple at the end of the street
  rect(g, 0.04, -0.62, 0.16, 0.62);
  fillInk(g, upx, "#efe8d8", 0.8);
  poly(g, [[0.02, -0.62], [0.12, -1.05], [0.22, -0.62]]);
  fillInk(g, upx, "#5a6a72", 0.8);
  g.beginPath(); g.arc(0.12, -0.5, 0.035, 0, TAU);
  fillInk(g, upx, "#fff", 0.5);
}

/**
 * Landmarks by city. `cma` / `muni` record the data id the placement was taken from (cities.json CMA id, or
 * municipalities.json CSDUID); x, y are that place's map km. dx, dy nudge the sprite (km) where two sit in one hex.
 * `major` landmarks show from mid zoom (Rpx >= 10), the rest from near zoom.
 */
export const LANDMARKS = [
  { id: "toronto", name: "Toronto", cma: "535", x: 3854.4, y: 4428.6, dx: 4, dy: 6, scale: 1.2, major: true, paint: paintToronto },
  { id: "mississauga", name: "Mississauga", muni: "3521005", x: 3836.0, y: 4450.8, dx: -10, dy: 2, scale: 0.72, paint: paintMississauga },
  { id: "oakville", name: "Oakville", muni: "3524001", x: 3834.8, y: 4465.6, dx: 13, dy: 12, scale: 0.58, minRpx: 30, paint: paintOakville },
  { id: "vancouver", name: "Vancouver", cma: "933", x: 591.0, y: 3595.5, dx: 0, dy: 6, scale: 1.15, major: true, paint: paintVancouver },
  { id: "montreal", name: "Montréal", cma: "462", x: 4246.5, y: 4109.3, dx: 0, dy: 6, scale: 1.15, major: true, paint: paintMontreal },
  { id: "quebec", name: "Québec", cma: "421", x: 4368.3, y: 3911.6, dx: 0, dy: 6, scale: 1.0, major: true, paint: paintQuebec },
  { id: "ottawa", name: "Ottawa", cma: "505", x: 4100.2, y: 4177.9, dx: 0, dy: 6, scale: 1.05, major: true, paint: paintOttawa },
  { id: "calgary", name: "Calgary", cma: "825", x: 1264.7, y: 3621.1, dx: 0, dy: 6, scale: 1.1, major: true, paint: paintCalgary },
  { id: "edmonton", name: "Edmonton", cma: "835", x: 1374.5, y: 3362.7, dx: 0, dy: 6, scale: 1.05, major: true, paint: paintEdmonton },
  { id: "winnipeg", name: "Winnipeg", cma: "602", x: 2426.8, y: 3917.9, dx: 0, dy: 6, scale: 1.0, major: true, paint: paintWinnipeg },
  { id: "halifax", name: "Halifax", cma: "205", x: 5010.8, y: 3881.4, dx: 0, dy: 6, scale: 0.95, major: true, paint: paintHalifax },
  { id: "stjohns", name: "St. John's", cma: "001", x: 5555.8, y: 3169.9, dx: 0, dy: 6, scale: 0.9, paint: paintStJohns },
  { id: "niagara", name: "Niagara Falls", muni: "3526043", x: 3894.0, y: 4495.3, dx: 6, dy: 4, scale: 0.75, paint: paintNiagara },
  { id: "charlottetown", name: "Charlottetown", cma: "105", x: 4961.0, y: 3709.8, dx: 0, dy: 6, scale: 0.8, paint: paintCharlottetown },
  { id: "victoria", name: "Victoria", cma: "935", x: 537.6, y: 3673.0, dx: 0, dy: 6, scale: 0.9, paint: paintVictoria },
  { id: "saskatoon", name: "Saskatoon", cma: "725", x: 1786.2, y: 3609.7, dx: 0, dy: 6, scale: 0.9, paint: paintSaskatoon },
  { id: "regina", name: "Regina", cma: "705", x: 1902.0, y: 3816.2, dx: 0, dy: 6, scale: 0.9, paint: paintRegina },
  { id: "whitehorse", name: "Whitehorse", cma: "990", x: 533.2, y: 2110.9, dx: 0, dy: 6, scale: 0.8, paint: paintWhitehorse },
  { id: "yellowknife", name: "Yellowknife", cma: "995", x: 1590.1, y: 2380.3, dx: 0, dy: 6, scale: 0.8, paint: paintYellowknife },
  { id: "iqaluit", name: "Iqaluit", muni: "6204003", x: 3804.3, y: 2091.7, dx: 0, dy: 6, scale: 0.75, paint: paintIqaluit },
];
const BY_ID = new Map(LANDMARKS.map((l) => [l.id, l]));

/** Stamp landmark `id` with its ground anchor at (x, y); k = ctx user units per art unit. */
export function drawLandmark(ctx, id, x, y, k) {
  const l = BY_ID.get(id);
  if (!l) return;
  const upx = bucketPx(deviceScale(ctx) * k, { min: 3, max: 200 });
  const spr = getSprite(`lm:${id}`, upx, LANDMARK_BOX, (g, u) => l.paint(g, u));
  drawSprite(ctx, spr, x, y, k);
}

/** Minimum hex radius (css px) at which a landmark shows. */
export const landmarkMinRpx = (l) => l.minRpx ?? (l.major ? 10 : 20);
/** km per art unit for a landmark on a grid of radius R. */
export const landmarkK = (l, R) => R * 0.62 * l.scale;

/** Every landmark in view (vp in km, with a margin for the tall sprites). Drawn after the city tiles. */
export function drawLandmarks(ctx, w, { Rpx, vp }) {
  if (Rpx < 10) return;
  const R = w.grid.R;
  const byId = w._cityById || (w._cityById = new Map([...w.cityByCell.values()].map((c) => [String(c.id), c])));
  for (const l of LANDMARKS) {
    if (Rpx < landmarkMinRpx(l)) continue;
    if (l.cma) {
      const c = byId.get(l.cma);
      if (c && cityIsDot(c, Rpx)) continue;
    }
    const k = landmarkK(l, R);
    const x = l.x + l.dx, y = l.y + l.dy;
    if (vp && (x + 1.6 * k < vp.x0 || x - 1.6 * k > vp.x1 || y + 0.5 * k < vp.y0 || y - 3.1 * k > vp.y1)) continue;
    drawLandmark(ctx, l.id, x, y, k);
  }
}
