// Canadian "staples": small decorative sprites scattered over hexes at close zoom, chosen deterministically per hex
// from the hex's biome, province, water and neighbours: canoes on Shield lakes, moose in the boreal, red maples in
// eastern hardwoods, grain elevators by prairie rail lines, barns and hay bales on farmland, lighthouses and fishing
// boats on the Atlantic coast, Muskoka-style cottages, sugar shacks, pumpjacks on oil and gas sites, outdoor rinks
// by prairie towns. All original Canvas art (no logos, uniforms or sacred imagery), cached per size bucket.
//
//   STAPLE_KINDS                         kind ids, in gallery order
//   STAPLES_MIN_RPX                      hex radius (css px) from which staples show (the close tier)
//   setAutumn(on) / autumn()             autumn tint for maples and hardwood staples (persisted in localStorage)
//   stapleFor(w, cell) → kind | null     the staple of a hex (cached per world)
//   drawStaple(ctx, kind, x, y, k, v)    k = user units per art unit, v = variant 0..3
//   drawStaples(ctx, cells, w, {Rpx})    every staple among the visible cells
import { bucketPx, deviceScale, getSprite, drawSprite } from "./sprites.js";
import { hash01 } from "../../hex.js";

const TAU = Math.PI * 2;
export const STAPLES_MIN_RPX = 44;
export const STAPLE_KINDS = ["canoe", "moose", "maple", "elevator", "barn", "hay", "lighthouse", "fishboat", "cottage", "sugarshack", "pumpjack", "rink"];
const BOX = { x0: -1.1, y0: -1.5, x1: 1.1, y1: 0.45 };

let AUTUMN = false;
try {
  AUTUMN = typeof localStorage !== "undefined" && localStorage.getItem("canciv.autumn") === "1";
} catch { /* private mode */ }
export const autumn = () => AUTUMN;
export function setAutumn(on) {
  AUTUMN = !!on;
  try { localStorage.setItem("canciv.autumn", AUTUMN ? "1" : "0"); } catch { /* ignore */ }
}

// --- painting --------------------------------------------------------------------------------------------------------

const INK = "rgba(28,20,10,.9)";
function ink(g, upx, wPx = 1, col = INK) {
  g.lineWidth = wPx / upx;
  g.strokeStyle = col;
  g.stroke();
}
function fi(g, upx, fill, wPx = 0.9) {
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
function shadow(g, rx = 0.8, ry = 0.18, x = 0.08, y = 0.05) {
  g.fillStyle = "rgba(18,12,4,.28)";
  g.beginPath();
  g.ellipse(x, y, rx, ry, 0, 0, TAU);
  g.fill();
}
function ripple(g, upx, x, y, w) {
  g.strokeStyle = "rgba(235,248,255,.75)";
  g.lineWidth = 0.9 / upx;
  g.beginPath();
  g.moveTo(x - w, y); g.quadraticCurveTo(x, y + 0.06, x + w, y);
  g.stroke();
}
function gable(g, upx, x, y, w, h, wall, roof, pitch = 0.55) {
  rect(g, x, y - h, w, h);
  fi(g, upx, wall);
  poly(g, [[x - 0.05, y - h], [x + w / 2, y - h - w * pitch], [x + w + 0.05, y - h]]);
  fi(g, upx, roof);
}

function paintCanoe(g, upx, v) {
  ripple(g, upx, -0.2, 0.18, 0.7);
  ripple(g, upx, 0.5, 0.3, 0.4);
  const hull = ["#c8352a", "#2f6a4a", "#d89a3a", "#2d5a7a"][v & 3];
  g.beginPath();
  g.moveTo(-0.95, -0.22);
  g.quadraticCurveTo(-0.6, 0.12, 0, 0.12);
  g.quadraticCurveTo(0.6, 0.12, 0.95, -0.22);
  g.quadraticCurveTo(0, -0.04, -0.95, -0.22);
  fi(g, upx, hull, 1);
  g.beginPath();
  g.moveTo(-0.9, -0.2); g.quadraticCurveTo(0, -0.02, 0.9, -0.2);
  ink(g, upx, 0.8, "rgba(255,235,200,.8)");
  // two paddlers
  for (const x of [-0.42, 0.38]) {
    g.beginPath(); g.arc(x, -0.42, 0.08, 0, TAU);
    fi(g, upx, "#e6c39a", 0.7);
    poly(g, [[x - 0.1, -0.08], [x - 0.08, -0.34], [x + 0.08, -0.34], [x + 0.1, -0.08]]);
    fi(g, upx, v & 1 ? "#a83a2e" : "#3a5a7a", 0.7);
    g.beginPath(); g.moveTo(x + 0.25, -0.5); g.lineTo(x - 0.15, 0.2);
    ink(g, upx, 1.3, "#7a5530");
  }
}

function paintMoose(g, upx, v) {
  shadow(g, 0.75, 0.14, 0.05, 0.02);
  const fur = v & 1 ? "#5a3e28" : "#4a3220";
  // legs
  g.strokeStyle = "#3a2818";
  g.lineWidth = Math.max(1.4 / upx, 0.07);
  for (const x of [-0.45, -0.3, 0.3, 0.45]) { g.beginPath(); g.moveTo(x, -0.35); g.lineTo(x + (x > 0 ? 0.03 : -0.02), 0.02); g.stroke(); }
  // body with the shoulder hump
  g.beginPath();
  g.moveTo(-0.6, -0.4);
  g.quadraticCurveTo(-0.62, -0.72, -0.25, -0.72);
  g.quadraticCurveTo(0.2, -0.9, 0.45, -0.78);
  g.quadraticCurveTo(0.62, -0.62, 0.55, -0.35);
  g.quadraticCurveTo(0, -0.28, -0.6, -0.4);
  fi(g, upx, fur, 1);
  // head and muzzle
  g.beginPath();
  g.moveTo(0.48, -0.75);
  g.quadraticCurveTo(0.7, -0.82, 0.88, -0.6);
  g.quadraticCurveTo(0.95, -0.48, 0.82, -0.45);
  g.quadraticCurveTo(0.65, -0.5, 0.52, -0.55);
  fi(g, upx, fur, 1);
  // bell
  g.beginPath(); g.moveTo(0.62, -0.5); g.quadraticCurveTo(0.6, -0.36, 0.66, -0.34);
  ink(g, upx, 1.2, "#3a2818");
  // palmate antlers (bulls only)
  if (v !== 3) {
    g.fillStyle = "#d8c49a";
    for (const s of [-1, 1]) {
      g.beginPath();
      const bx = 0.62, by = -0.8;
      g.moveTo(bx, by);
      g.quadraticCurveTo(bx + s * 0.2 - 0.05, by - 0.12, bx + s * 0.35 - 0.05, by - 0.3);
      for (let k = 0; k < 4; k++) g.lineTo(bx + s * (0.3 - k * 0.08) - 0.05, by - 0.36 + (k % 2) * 0.06);
      g.quadraticCurveTo(bx + s * 0.05, by - 0.16, bx, by);
      g.fill();
      ink(g, upx, 0.7);
    }
  }
  g.fillStyle = "#120c06";
  g.beginPath(); g.arc(0.72, -0.66, 0.025, 0, TAU); g.fill();
}

function paintMaple(g, upx, v) {
  shadow(g, 0.6, 0.14);
  const pal = AUTUMN
    ? [["#d8402a", "#f07a2a"], ["#e8a02a", "#f6c84a"], ["#b8302a", "#e8582a"], ["#d85a2a", "#f2a03a"]]
    : [["#c8352a", "#e86a3a"], ["#4f7a35", "#6f9a45"], ["#b8402a", "#e0803a"], ["#5a8a3a", "#c8402a"]];
  const [a, b] = pal[v & 3];
  rect(g, -0.06, -0.5, 0.12, 0.52);
  fi(g, upx, "#5a3e28", 0.7);
  for (const [x, y, r, c] of [[-0.32, -0.7, 0.32, a], [0.3, -0.72, 0.34, a], [0, -1.0, 0.4, b], [-0.05, -0.62, 0.3, b]]) {
    g.beginPath(); g.arc(x, y, r, 0, TAU);
    fi(g, upx, c, 0.8);
  }
  g.fillStyle = "rgba(255,240,200,.25)";
  g.beginPath(); g.arc(-0.15, -1.1, 0.16, 0, TAU); g.fill();
  if (AUTUMN) {
    g.fillStyle = a;
    for (let k = 0; k < 6; k++) g.fillRect(-0.6 + k * 0.22, 0.04 + (k % 2) * 0.06, 0.07, 0.04);
  }
}

function paintElevator(g, upx, v) {
  shadow(g, 0.85, 0.16);
  // rail track in front
  g.strokeStyle = "#5a4a3a";
  g.lineWidth = 1 / upx;
  g.beginPath(); g.moveTo(-1.05, 0.2); g.lineTo(1.05, 0.12); g.moveTo(-1.05, 0.28); g.lineTo(1.05, 0.2); g.stroke();
  for (let k = 0; k < 10; k++) { g.beginPath(); g.moveTo(-1 + k * 0.22, 0.17); g.lineTo(-1 + k * 0.22, 0.31 - k * 0.008); g.stroke(); }
  const col = ["#b8432f", "#d6a440", "#8a8a7a", "#2d5a7a"][v & 3];
  const x = -0.35, h = 1.05, w = 0.42;
  rect(g, x, -h, w, h);
  fi(g, upx, col, 1);
  g.fillStyle = "rgba(0,0,0,.18)";
  g.fillRect(x + w * 0.6, -h, w * 0.4, h);
  rect(g, x + 0.08, -h - 0.22, w - 0.16, 0.22);
  fi(g, upx, col, 0.8);
  poly(g, [[x + 0.05, -h - 0.22], [x + w / 2, -h - 0.34], [x + w - 0.05, -h - 0.22]]);
  fi(g, upx, "#6a6a6a", 0.7);
  poly(g, [[x - 0.03, -h], [x + w / 2, -h - 0.1], [x + w + 0.03, -h]]);
  fi(g, upx, "#6a6a6a", 0.7);
  rect(g, x + w, -0.45, 0.32, 0.45);
  fi(g, upx, col, 0.8);
  g.fillStyle = "#efe4c6";
  g.fillRect(x + 0.06, -h * 0.75, w - 0.12, 0.08);
  // a boxcar
  rect(g, 0.25, -0.05, 0.6, 0.22);
  fi(g, upx, "#7a3a2a", 0.8);
}

function paintBarn(g, upx, v) {
  shadow(g, 0.95, 0.18);
  const red = v & 1 ? "#a8322a" : "#b8432f";
  // gambrel barn
  const x = -0.75, w = 0.85, h = 0.45;
  rect(g, x, -h, w, h);
  fi(g, upx, red, 1);
  poly(g, [[x - 0.04, -h], [x + 0.12, -h - 0.25], [x + w / 2, -h - 0.38], [x + w - 0.12, -h - 0.25], [x + w + 0.04, -h]]);
  fi(g, upx, "#5a5a5a", 0.9);
  g.strokeStyle = "#f4ecd8";
  g.lineWidth = Math.max(1 / upx, 0.03);
  rect(g, x + w * 0.32, -0.32, w * 0.36, 0.32);
  g.stroke();
  g.beginPath(); g.moveTo(x + w * 0.32, -0.32); g.lineTo(x + w * 0.68, 0); g.moveTo(x + w * 0.68, -0.32); g.lineTo(x + w * 0.32, 0); g.stroke();
  // silo
  rect(g, 0.2, -0.85, 0.22, 0.85);
  fi(g, upx, "#c9c2b0", 0.9);
  g.beginPath(); g.arc(0.31, -0.85, 0.11, Math.PI, 0); fi(g, upx, "#8a8a8a", 0.8);
  // hay bales
  if (v & 2) for (const bx of [0.65, 0.88]) { g.beginPath(); g.arc(bx, -0.1, 0.1, 0, TAU); fi(g, upx, "#e0c070", 0.7); }
}

function paintHay(g, upx, v) {
  // a field with round bales in rows
  g.strokeStyle = "rgba(120,90,30,.35)";
  g.lineWidth = 1 / upx;
  for (let k = 0; k < 5; k++) { g.beginPath(); g.moveTo(-1, -0.4 + k * 0.17); g.lineTo(1, -0.5 + k * 0.17); g.stroke(); }
  const pts = [[-0.6, -0.2], [-0.15, -0.28], [0.35, -0.12], [0.75, -0.25], [-0.35, 0.12], [0.2, 0.18]];
  for (const [k, [x, y]] of pts.entries()) {
    if (((v + k) % 5) === 4) continue;
    g.fillStyle = "rgba(18,12,4,.25)";
    g.beginPath(); g.ellipse(x + 0.08, y + 0.1, 0.18, 0.06, 0, 0, TAU); g.fill();
    g.beginPath(); g.ellipse(x, y, 0.17, 0.15, 0, 0, TAU);
    fi(g, upx, "#e0c070", 0.8);
    g.beginPath(); g.ellipse(x - 0.06, y, 0.07, 0.12, 0, 0, TAU);
    g.fillStyle = "#c8a24a"; g.fill();
    g.beginPath(); g.arc(x - 0.06, y, 0.03, 0, TAU); ink(g, upx, 0.6, "rgba(90,60,20,.7)");
  }
}

function paintLighthouse(g, upx, v) {
  // rocks + tower + keeper's house
  g.beginPath();
  g.moveTo(-0.9, 0.15); g.quadraticCurveTo(-0.6, -0.25, 0, -0.22); g.quadraticCurveTo(0.6, -0.25, 0.9, 0.15); g.closePath();
  fi(g, upx, "#8a8478", 0.9);
  ripple(g, upx, -0.7, 0.3, 0.3);
  ripple(g, upx, 0.6, 0.32, 0.3);
  const stripe = v & 1 ? "#c8352a" : "#2a2a2a";
  const x = 0.1, h = 1.15, y = -0.18;
  poly(g, [[x - 0.17, y], [x - 0.11, y - h], [x + 0.11, y - h], [x + 0.17, y]]);
  fi(g, upx, "#f6f1e6", 1);
  g.save(); g.clip();
  g.fillStyle = stripe;
  if (v & 2) { g.fillRect(x - 0.2, y - h * 0.6, 0.4, h * 0.2); g.fillRect(x - 0.2, y - h * 0.2, 0.4, h * 0.2); }
  else g.fillRect(x - 0.2, y - h * 0.35, 0.4, h * 0.1);
  g.fillStyle = "rgba(0,0,0,.14)";
  g.fillRect(x, y - h, 0.2, h);
  g.restore();
  rect(g, x - 0.12, y - h - 0.14, 0.24, 0.14);
  fi(g, upx, "#ffe58a", 0.8);
  poly(g, [[x - 0.15, y - h - 0.14], [x, y - h - 0.3], [x + 0.15, y - h - 0.14]]);
  fi(g, upx, stripe, 0.8);
  g.fillStyle = "rgba(255,240,170,.35)";
  poly(g, [[x + 0.1, y - h - 0.08], [x + 1.0, y - h - 0.25], [x + 1.0, y - h + 0.08]]);
  g.fill();
  gable(g, upx, -0.6, -0.16, 0.42, 0.28, "#f2ead8", "#b8432f");
}

function paintFishboat(g, upx, v) {
  ripple(g, upx, -0.5, 0.25, 0.4);
  ripple(g, upx, 0.4, 0.3, 0.35);
  const hull = ["#2d5a7a", "#c8352a", "#2f6a4a", "#e8b830"][v & 3];
  g.beginPath();
  g.moveTo(-0.95, -0.2); g.lineTo(0.95, -0.28); g.lineTo(0.7, 0.12); g.lineTo(-0.75, 0.12); g.closePath();
  fi(g, upx, hull, 1);
  g.fillStyle = "#f4ecd8";
  g.fillRect(-0.9, -0.2, 1.8, 0.05);
  rect(g, 0.15, -0.6, 0.4, 0.38);
  fi(g, upx, "#f4efe2", 0.8);
  g.fillStyle = "#6f9fbf";
  g.fillRect(0.2, -0.52, 0.12, 0.1); g.fillRect(0.38, -0.52, 0.12, 0.1);
  // mast + boom
  g.beginPath(); g.moveTo(-0.3, -0.22); g.lineTo(-0.3, -1.1); g.moveTo(-0.3, -1.0); g.lineTo(-0.85, -0.3);
  ink(g, upx, 1);
  // traps / gear on deck
  for (const x of [-0.75, -0.55]) { rect(g, x, -0.36, 0.16, 0.14); fi(g, upx, "#c8a26a", 0.6); }
  g.fillStyle = "#f4f4f4";
  for (let k = 0; k < 2; k++) { g.beginPath(); g.moveTo(0.7 + k * 0.2, -1.0 - k * 0.1); g.lineTo(0.8 + k * 0.2, -1.04 - k * 0.1); g.lineTo(0.9 + k * 0.2, -1.0 - k * 0.1); ink(g, upx, 0.8, "rgba(60,60,60,.8)"); }
}

function chair(g, upx, x, y, col) {
  poly(g, [[x - 0.09, y], [x - 0.12, y - 0.3], [x + 0.06, y - 0.32], [x + 0.08, y]]);
  fi(g, upx, col, 0.6);
  rect(g, x - 0.12, y - 0.14, 0.26, 0.05);
  fi(g, upx, col, 0.5);
}

function paintCottage(g, upx, v) {
  // dock on the lake, cottage behind, two lakeside chairs, a pine
  g.fillStyle = "#3f83b3";
  g.beginPath(); g.ellipse(0.3, 0.25, 0.8, 0.18, 0, 0, TAU); g.fill();
  ripple(g, upx, 0.4, 0.28, 0.3);
  rect(g, 0.0, 0.02, 0.85, 0.08);
  fi(g, upx, "#a88a62", 0.7);
  for (const x of [0.15, 0.45, 0.75]) { g.beginPath(); g.moveTo(x, 0.1); g.lineTo(x, 0.2); ink(g, upx, 0.8, "#5a4030"); }
  shadow(g, 0.6, 0.12, -0.35, -0.05);
  const wall = ["#8a5a36", "#3f6a8a", "#a8402e", "#5f7a4a"][v & 3];
  gable(g, upx, -0.85, -0.08, 0.62, 0.38, wall, "#3a3a3a", 0.5);
  g.fillStyle = "rgba(255,240,190,.9)";
  g.fillRect(-0.72, -0.34, 0.14, 0.12); g.fillRect(-0.45, -0.34, 0.14, 0.12);
  rect(g, -0.25, -0.78, 0.08, 0.2); fi(g, upx, "#8a8478", 0.6);
  chair(g, upx, 0.35, 0.02, ["#c8352a", "#e8b830", "#2f6a4a", "#2d5a7a"][(v + 1) & 3]);
  chair(g, upx, 0.65, 0.02, ["#e8b830", "#2d5a7a", "#c8352a", "#f4ecd8"][v & 3]);
  // pine
  const px = 0.85, py = -0.05, h = 1.1;
  poly(g, [[px, py - h], [px + 0.25, py - h * 0.45], [px + 0.12, py - h * 0.45], [px + 0.3, py], [px - 0.3, py], [px - 0.12, py - h * 0.45], [px - 0.25, py - h * 0.45]]);
  fi(g, upx, "#2f5a3a", 0.8);
}

function paintSugarshack(g, upx, v) {
  // snow on the ground, a shack with a steam cupola, buckets on maples
  g.fillStyle = "rgba(246,248,250,.85)";
  g.beginPath(); g.ellipse(0, 0.05, 1.0, 0.22, 0, 0, TAU); g.fill();
  shadow(g, 0.6, 0.12, -0.15, 0.02);
  gable(g, upx, -0.6, 0, 0.75, 0.4, "#8a5a36", "#6a6a6a", 0.42);
  g.fillStyle = "rgba(0,0,0,.25)";
  for (let k = 1; k < 6; k++) g.fillRect(-0.6 + k * 0.125, -0.4, 0.012, 0.4);
  rect(g, -0.32, -0.78, 0.2, 0.12); fi(g, upx, "#8a5a36", 0.6);
  poly(g, [[-0.36, -0.78], [-0.22, -0.88], [-0.08, -0.78]]); fi(g, upx, "#6a6a6a", 0.6);
  // steam
  g.fillStyle = "rgba(255,255,255,.8)";
  for (const [x, y, r] of [[-0.2, -1.0, 0.1], [-0.1, -1.15, 0.13], [0.05, -1.32, 0.11]]) { g.beginPath(); g.arc(x, y, r, 0, TAU); g.fill(); }
  // bare maples with buckets
  for (const tx of [0.45, 0.82]) {
    rect(g, tx - 0.05, -0.85, 0.1, 0.87); fi(g, upx, "#5a3e28", 0.6);
    g.beginPath();
    g.moveTo(tx, -0.6); g.lineTo(tx - 0.2, -0.95); g.moveTo(tx, -0.7); g.lineTo(tx + 0.18, -1.0); g.moveTo(tx, -0.85); g.lineTo(tx, -1.1);
    ink(g, upx, 1.4, "#5a3e28");
    rect(g, tx + 0.05, -0.38, 0.1, 0.1); fi(g, upx, "#b8c0c8", 0.6);
  }
  if (v & 1) { g.fillStyle = AUTUMN ? "#d8402a" : "#c8352a"; g.fillRect(-0.05, -0.12, 0.12, 0.12); }
}

function paintPumpjack(g, upx, v) {
  shadow(g, 0.85, 0.14);
  rect(g, -0.85, -0.06, 1.6, 0.08); fi(g, upx, "#6a6258", 0.7);
  // A-frame
  poly(g, [[-0.25, -0.02], [0.0, -0.82], [0.25, -0.02], [0.15, -0.02], [0.0, -0.6], [-0.15, -0.02]]);
  fi(g, upx, "#5a5a5a", 0.8);
  // walking beam (tilted by variant)
  const tilt = [-0.12, 0.0, 0.1, -0.05][v & 3];
  g.save();
  g.translate(0, -0.82);
  g.rotate(tilt);
  rect(g, -0.75, -0.06, 1.25, 0.1); fi(g, upx, v & 1 ? "#e8b830" : "#c8352a", 0.9);
  // horse head
  g.beginPath(); g.moveTo(-0.75, -0.1); g.quadraticCurveTo(-0.98, 0.05, -0.8, 0.3); g.lineTo(-0.7, 0.3); g.lineTo(-0.7, -0.1); g.closePath();
  fi(g, upx, v & 1 ? "#e8b830" : "#c8352a", 0.8);
  g.restore();
  // polished rod + wellhead
  g.beginPath(); g.moveTo(-0.8, -0.5 + tilt * 0.7); g.lineTo(-0.8, -0.05); ink(g, upx, 1.1, "#3a3a3a");
  rect(g, -0.88, -0.14, 0.16, 0.1); fi(g, upx, "#7a7a7a", 0.6);
  // crank + counterweight
  g.beginPath(); g.arc(0.45, -0.3, 0.18, 0, TAU); fi(g, upx, "#4a4a4a", 0.8);
  g.beginPath(); g.moveTo(0.45, -0.3); g.lineTo(0.45, -0.78 + tilt); ink(g, upx, 1.2, "#3a3a3a");
  rect(g, 0.55, -0.22, 0.2, 0.16); fi(g, upx, "#6a6a6a", 0.6);
}

function paintRink(g, upx, v) {
  // a boarded outdoor rink with skaters (no logos), snowbanks and a warming hut
  g.fillStyle = "rgba(246,248,250,.9)";
  g.beginPath(); g.ellipse(0, 0.0, 1.05, 0.32, 0, 0, TAU); g.fill();
  g.beginPath();
  g.roundRect ? g.roundRect(-0.85, -0.3, 1.5, 0.5, 0.18) : g.rect(-0.85, -0.3, 1.5, 0.5);
  g.fillStyle = "#dcecf4";
  g.fill();
  g.lineWidth = Math.max(1.6 / upx, 0.04);
  g.strokeStyle = "#8a5a36";
  g.stroke();
  g.strokeStyle = "rgba(200,53,42,.7)";
  g.lineWidth = 1 / upx;
  g.beginPath(); g.moveTo(-0.1, -0.3); g.lineTo(-0.1, 0.2); g.stroke();
  g.strokeStyle = "rgba(40,90,160,.6)";
  g.beginPath(); g.moveTo(-0.45, -0.3); g.lineTo(-0.45, 0.2); g.moveTo(0.25, -0.3); g.lineTo(0.25, 0.2); g.stroke();
  // nets
  for (const x of [-0.78, 0.58]) { rect(g, x, -0.1, 0.07, 0.1); ink(g, upx, 0.8, "#c8352a"); }
  // skaters
  const sk = [[-0.6, -0.05, "#c8352a"], [-0.25, 0.05, "#2d5a7a"], [0.1, -0.12, "#e8b830"], [0.4, 0.06, "#2f6a4a"]];
  for (const [k, [x, y, c]] of sk.entries()) {
    if (((v + k) & 3) === 3) continue;
    poly(g, [[x - 0.05, y], [x - 0.04, y - 0.2], [x + 0.04, y - 0.2], [x + 0.05, y]]);
    fi(g, upx, c, 0.6);
    g.beginPath(); g.arc(x, y - 0.25, 0.045, 0, TAU); fi(g, upx, "#e6c39a", 0.5);
    g.beginPath(); g.moveTo(x + 0.04, y - 0.12); g.lineTo(x + 0.14, y + 0.02); ink(g, upx, 0.9, "#5a3e28");
  }
  // warming hut
  gable(g, upx, 0.72, -0.12, 0.3, 0.22, "#a8402e", "#4a4a4a");
}

const PAINT = {
  canoe: paintCanoe, moose: paintMoose, maple: paintMaple, elevator: paintElevator, barn: paintBarn, hay: paintHay,
  lighthouse: paintLighthouse, fishboat: paintFishboat, cottage: paintCottage, sugarshack: paintSugarshack,
  pumpjack: paintPumpjack, rink: paintRink,
};

export function drawStaple(ctx, kind, x, y, k, v = 0) {
  const p = PAINT[kind];
  if (!p) return;
  const upx = bucketPx(deviceScale(ctx) * k, { min: 3, max: 160 });
  const tint = kind === "maple" || kind === "sugarshack" ? (AUTUMN ? ":a" : "") : "";
  const spr = getSprite(`st:${kind}:${v & 3}${tint}`, upx, BOX, (g, u) => p(g, u, v & 3));
  drawSprite(ctx, spr, x, y, k);
}

// --- placement -------------------------------------------------------------------------------------------------------

// Province abbreviation groups (world.json states[].abbr)
const ATLANTIC = new Set(["NL", "PE", "NS", "NB"]);
const PRAIRIE = new Set(["AB", "SK", "MB"]);
const EAST = new Set(["ON", "QC", "NB", "NS", "PE"]);
// Boxes (map km) for regional staples
const COTTAGE = { x0: 3680, x1: 3990, y0: 4180, y1: 4370 }; // Muskoka / Haliburton / Kawarthas
const MAPLE_QC = { x0: 4120, x1: 4560, y0: 3980, y1: 4250 }; // southern Québec (Montérégie, Estrie, Beauce)

const NONE = 255;
const kindIdx = new Map(STAPLE_KINDS.map((k, i) => [k, i]));
const cacheByWorld = new WeakMap();
let railCells = null; // Set of cells on a rail line (infrastructure.json), loaded lazily
let railLoading = false;
function loadRail() {
  if (railLoading || typeof fetch === "undefined") return;
  railLoading = true;
  fetch(new URL("../../../data/infrastructure.json", import.meta.url))
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => {
      const s = new Set();
      for (const [a, b] of d?.rail || []) { s.add(a); s.add(b); }
      railCells = s;
      for (const w of worlds) cacheByWorld.delete(w);
    })
    .catch(() => { railCells = new Set(); });
}
const worlds = new Set();

/** The staple kind for a hex, or null. Deterministic: depends only on the world data and the cell id. */
export function stapleFor(w, cell) {
  let arr = cacheByWorld.get(w);
  if (!arr) {
    arr = new Uint8Array(w.grid.size).fill(254); // 254 = not computed yet
    cacheByWorld.set(w, arr);
    worlds.add(w);
    if (!railCells) loadRail();
  }
  let v = arr[cell];
  if (v === 254) {
    const k = computeStaple(w, cell);
    v = arr[cell] = k == null ? NONE : kindIdx.get(k);
  }
  return v === NONE ? null : STAPLE_KINDS[v];
}

function computeStaple(w, i) {
  const raw = w.raw, g = w.grid;
  if (w.cityByCell.has(i)) return null;
  const abbrOf = (n) => raw.states?.[raw.owner?.[n]]?.abbr || "";
  const h = hash01(i, 911);
  const x = g.cx(i), y = g.cy(i);
  const wat = raw.water[i];
  const nb = [];
  for (let d = 0; d < 6; d++) nb.push(g.neighbour(i, d));
  const nWater = (t) => nb.filter((n) => n >= 0 && (t ? raw.water[n] === t : raw.water[n] > 0)).length;
  const nCover = (set) => nb.filter((n) => n >= 0 && !raw.water[n] && set.includes(raw.cover[n])).length;
  if (wat) {
    // water hexes have no owner: use the provinces of the shore
    const shore = nb.filter((n) => n >= 0 && !raw.water[n] && abbrOf(n));
    if (!shore.length) return null;
    // lakes in the Shield / boreal: canoes; Atlantic coastal water: fishing boats
    if (wat === 3 && nCover([1, 2, 3, 8]) >= 1 && h < 0.45) return "canoe";
    if (wat === 2 && h < 0.4 && shore.some((n) => ATLANTIC.has(abbrOf(n)))) return "fishboat";
    return null;
  }
  const abbr = abbrOf(i);
  if (!abbr) return null;
  const cov = raw.cover[i];
  const crop = raw.pct?.crop?.[i] ?? 0;
  const res = w.resources?.byCell?.get(i);
  if (res && PRAIRIE.has(abbr) && res.some((r) => /^(oil|gas|oil_sands)$/.test(r.type)) && h < 0.85) return "pumpjack";
  if (ATLANTIC.has(abbr) && nWater(2) + nWater(1) >= 2 && h < 0.35) return "lighthouse";
  const inBox = (b) => x >= b.x0 && x <= b.x1 && y >= b.y0 && y <= b.y1;
  if (abbr === "ON" && inBox(COTTAGE) && [1, 2, 3, 8].includes(cov) && (h < 0.5 || nWater(3))) return "cottage";
  if (abbr === "QC" && inBox(MAPLE_QC) && (([1, 3].includes(cov) && h < 0.6) || (cov === 7 && h < 0.2))) return "sugarshack";
  if (PRAIRIE.has(abbr) && (cov === 7 || cov === 5)) {
    const nearTown = nb.some((n) => n >= 0 && w.cityByCell.has(n));
    if (nearTown && h < 0.3) return "rink";
    if ((railCells ? railCells.has(i) : h < 0.12) && h < 0.5) return "elevator";
    if (h > 0.84) return "hay";
    if (h > 0.7) return "barn";
    return null;
  }
  if (EAST.has(abbr) && (cov === 7 || cov === 6 || crop >= 30)) return h < 0.45 ? "barn" : h > 0.8 ? "hay" : null;
  if (cov === 1 && EAST.has(abbr) && h < 0.4) return "maple";
  if ((cov === 2 || cov === 3) && h < 0.07) return "moose";
  if (cov === 3 && EAST.has(abbr) && h > 0.85) return "maple";
  return null;
}

/** Every staple among `cells` (close zoom only). Each sits off the hex centre so it does not cover the main glyph. */
export function drawStaples(ctx, cells, w, { Rpx }) {
  if (Rpx < STAPLES_MIN_RPX) return;
  const g = w.grid, R = g.R;
  const k = R * 0.3;
  for (const i of cells) {
    const kind = stapleFor(w, i);
    if (!kind) continue;
    const a = hash01(i, 37) * TAU;
    const water = w.raw.water[i] > 0;
    const r = water ? 0.15 * R : 0.42 * R;
    const x = g.cx(i) + Math.cos(a) * r, y = g.cy(i) + Math.sin(a) * r * 0.75 + R * 0.12;
    drawStaple(ctx, kind, x, y, k * (0.9 + hash01(i, 5) * 0.25), Math.floor(hash01(i, 71) * 4));
  }
}
