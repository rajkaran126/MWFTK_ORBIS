// Application-generated decorative previews for the homepage (used when video is unavailable).
// These are illustrations, not physical simulation output.

export interface Rect { cx: number; cy: number; w: number; h: number }
type Ctx = CanvasRenderingContext2D;

export interface Star { x: number; y: number; r: number; a: number }

export function makeStars(n: number, seed = 7): Star[] {
  let s = seed;
  const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647);
  return Array.from({ length: n }, () => ({ x: rnd(), y: rnd(), r: rnd() * 1.1 + 0.2, a: rnd() * 0.7 + 0.15 }));
}

export function drawStars(ctx: Ctx, W: number, H: number, stars: Star[], warp = 0) {
  ctx.fillStyle = "#fff";
  ctx.strokeStyle = "#fff";
  for (const st of stars) {
    const x = st.x * W, y = st.y * H;
    ctx.globalAlpha = st.a;
    if (warp > 0.01) {
      // streak radially away from the centre during the approach
      const dx = x - W / 2, dy = y - H / 2;
      ctx.lineWidth = st.r;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(x + dx * warp * 0.08, y + dy * warp * 0.08);
      ctx.stroke();
    } else {
      ctx.beginPath();
      ctx.arc(x, y, st.r, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.globalAlpha = 1;
}

/** Shaded sphere with atmospheric limb. `tint` picks monochrome or blue Earth. */
export function drawEarth(ctx: Ctx, cx: number, cy: number, R: number, t: number, tint: "mono" | "blue") {
  const sun = { x: cx - R * 0.55, y: cy - R * 0.6 };
  // atmosphere glow
  const glow = ctx.createRadialGradient(cx, cy, R * 0.98, cx, cy, R * 1.12);
  glow.addColorStop(0, tint === "blue" ? "rgba(120,170,255,.55)" : "rgba(230,235,245,.45)");
  glow.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = glow;
  ctx.beginPath();
  ctx.arc(cx, cy, R * 1.12, 0, Math.PI * 2);
  ctx.fill();
  // body
  const body = ctx.createRadialGradient(sun.x, sun.y, R * 0.05, cx, cy, R);
  if (tint === "blue") {
    body.addColorStop(0, "#5f8fd6");
    body.addColorStop(0.45, "#1d3f78");
    body.addColorStop(1, "#040b18");
  } else {
    body.addColorStop(0, "#9aa0a8");
    body.addColorStop(0.5, "#2c2f34");
    body.addColorStop(1, "#060606");
  }
  ctx.save();
  ctx.beginPath();
  ctx.arc(cx, cy, R, 0, Math.PI * 2);
  ctx.fillStyle = body;
  ctx.fill();
  ctx.clip();
  // drifting cloud bands
  ctx.globalAlpha = tint === "blue" ? 0.16 : 0.1;
  ctx.strokeStyle = "#fff";
  for (let i = 0; i < 7; i++) {
    const yy = cy - R + (i + 0.5) * ((2 * R) / 7);
    const off = ((t * 8 + i * 97) % (R * 2)) - R;
    ctx.lineWidth = R * 0.025;
    ctx.beginPath();
    ctx.ellipse(cx + off, yy, R * 0.55, R * 0.04, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.restore();
  // sunlit limb rim
  ctx.globalAlpha = 0.5;
  ctx.strokeStyle = tint === "blue" ? "#9cc3ff" : "#e9edf3";
  ctx.lineWidth = Math.max(1, R * 0.006);
  ctx.beginPath();
  ctx.arc(cx, cy, R, Math.PI * 1.05, Math.PI * 1.75);
  ctx.stroke();
  ctx.globalAlpha = 1;
}

const STARS = makeStars(220, 11);

export function drawHomeBackground(ctx: Ctx, W: number, H: number, t: number) {
  ctx.fillStyle = "#090807";
  ctx.fillRect(0, 0, W, H);
  drawStars(ctx, W, H, STARS);
  drawEarth(ctx, W * 0.5, H * 1.42, H * 0.98, t, "mono");
}

/** Preloader approach: Earth grows from a point into the background composition. */
export function drawApproach(ctx: Ctx, W: number, H: number, t: number, p: number) {
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, W, H);
  drawStars(ctx, W, H, STARS, Math.sin(p * Math.PI) * 1.2);
  const R = H * (0.04 + 0.94 * p * p);
  drawEarth(ctx, W * 0.5, H * (0.5 + 0.92 * p * p), R, t, "mono");
}

const SIM_STARS = makeStars(140, 23);

/** Satellite orbiting Earth — anchored to the portal's rest rect (screen-locked). */
export function drawSimulatorPreview(ctx: Ctx, W: number, H: number, t: number, a: Rect) {
  ctx.fillStyle = "#02040a";
  ctx.fillRect(0, 0, W, H);
  drawStars(ctx, W, H, SIM_STARS);
  const R = a.w * 0.62;
  const ecx = a.cx, ecy = a.cy + a.h * 0.55;
  drawEarth(ctx, ecx, ecy, R, t, "blue");
  // orbit + satellite
  const orx = R * 1.28, ory = R * 0.34, tilt = -0.32;
  ctx.save();
  ctx.translate(ecx, ecy);
  ctx.rotate(tilt);
  ctx.strokeStyle = "rgba(121,82,204,.85)";
  ctx.lineWidth = 1.2;
  ctx.setLineDash([]);
  ctx.beginPath();
  ctx.ellipse(0, 0, orx, ory, 0, Math.PI, Math.PI * 2);
  ctx.stroke();
  const th = Math.PI + ((t * 0.18) % 1) * Math.PI;
  const sx = Math.cos(th) * orx, sy = Math.sin(th) * ory;
  ctx.translate(sx, sy);
  ctx.rotate(-tilt);
  const u = a.w * 0.018;
  ctx.fillStyle = "#c9a227";
  ctx.fillRect(-u, -u, u * 2, u * 2);
  ctx.fillStyle = "#3977c8";
  ctx.fillRect(-u * 6, -u * 0.6, u * 4.4, u * 1.2);
  ctx.fillRect(u * 1.6, -u * 0.6, u * 4.4, u * 1.2);
  ctx.restore();
}

/** Abstract mission-control workstation — anchored to the portal's rest rect. */
export function drawGroundPreview(ctx: Ctx, W: number, H: number, t: number, a: Rect) {
  ctx.fillStyle = "#071426";
  ctx.fillRect(0, 0, W, H);
  const x0 = a.cx - a.w / 2, y0 = a.cy - a.h / 2;
  ctx.strokeStyle = "rgba(168,175,186,.08)";
  ctx.lineWidth = 1;
  for (let gx = x0 % 24; gx < W; gx += 24) { ctx.beginPath(); ctx.moveTo(gx, 0); ctx.lineTo(gx, H); ctx.stroke(); }
  for (let gy = y0 % 24; gy < H; gy += 24) { ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(W, gy); ctx.stroke(); }
  // orbital viewport
  const vx = a.cx - a.w * 0.08, vy = a.cy - a.h * 0.12, vr = a.w * 0.26;
  ctx.fillStyle = "#020610";
  ctx.beginPath(); ctx.arc(vx, vy, vr * 1.35, 0, Math.PI * 2); ctx.fill();
  drawEarth(ctx, vx, vy, vr, t, "blue");
  ctx.strokeStyle = "rgba(121,82,204,.9)";
  ctx.beginPath(); ctx.ellipse(vx, vy, vr * 1.25, vr * 0.45, -0.4, 0, Math.PI * 2); ctx.stroke();
  ctx.strokeStyle = "rgba(240,180,60,.85)";
  ctx.beginPath(); ctx.ellipse(vx, vy, vr * 1.18, vr * 0.55, 0.5, 0, Math.PI * 2); ctx.stroke();
  // panels with live-looking traces
  const panels = [
    [a.cx + a.w * 0.2, a.cy - a.h * 0.34], [a.cx + a.w * 0.2, a.cy - a.h * 0.12],
    [a.cx - a.w * 0.42, a.cy + a.h * 0.2], [a.cx - a.w * 0.02, a.cy + a.h * 0.2],
  ];
  const pw = a.w * 0.36, ph = a.h * 0.16;
  panels.forEach(([px, py], i) => {
    ctx.fillStyle = "rgba(234,227,246,.06)";
    ctx.strokeStyle = "rgba(234,227,246,.18)";
    ctx.beginPath(); ctx.roundRect(px, py, pw, ph, 6); ctx.fill(); ctx.stroke();
    ctx.strokeStyle = i % 2 ? "#7952cc" : "#3977c8";
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    for (let k = 0; k <= 24; k++) {
      const xx = px + 8 + (k / 24) * (pw - 16);
      const yy = py + ph * 0.6 - Math.sin(k * 0.55 + t * 1.3 + i) * ph * 0.18 - (k / 24) * ph * 0.15 * (i - 1.5);
      k ? ctx.lineTo(xx, yy) : ctx.moveTo(xx, yy);
    }
    ctx.stroke();
    ctx.lineWidth = 1;
  });
}
