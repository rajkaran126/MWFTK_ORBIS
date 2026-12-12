// Imperative controller for the homepage "portal" experience (preloader, canvas mask with fake 3D,
// travel transition, custom cursor). React renders the static DOM; this module drives it.
// Two states: mars = SIMULATION, earth = WORKSPACE (ground station).
import { project, roundedRectPoints } from "../../animation/portalMath";
import { ASSETS } from "../../services/media";
import { drawGroundPreview, drawHomeBackground, drawSimulatorPreview, type Rect } from "../../rendering/proceduralScenes";

export type FeatureKey = "mars" | "earth";
type Scene = (ctx: CanvasRenderingContext2D, W: number, H: number, t: number, a: Rect) => void;

export interface FeatureState {
  name: string;
  title: string;
  number: string; // number of the NEXT destination
  next: FeatureKey;
  portal: string; // footage seen through the portal / played on travel
  background: string;
  route: string;
  cta: string;
  facts: [string, string][];
  fallback: Scene; // drawn in the portal when its footage is unavailable
}

export const STATES: Record<FeatureKey, FeatureState> = {
  mars: {
    name: "Simulation",
    title: "SIMULATION",
    number: "[02]",
    next: "earth",
    portal: ASSETS.TO_EARTH,
    background: "mars-background",
    route: "/simulator",
    cta: "Enter Simulation",
    facts: [
      ["Role:", "Laptop 01 — the simulated orbital environment around a high-detail Earth."],
      ["Physics:", "Orbits are propagated on the central server; this view only renders them."],
      ["Views:", "Global, satellite-follow, conjunction-inspection and manoeuvre-comparison cameras."],
      ["Data:", "Real public orbit data (estimates, not on-board telemetry); practice copies are clearly labelled."],
    ],
    fallback: drawGroundPreview,
  },
  earth: {
    name: "Workspace",
    title: "WORKSPACE",
    number: "[01]",
    next: "mars",
    portal: ASSETS.TO_MARS,
    background: "earth-background",
    route: "/ground-station",
    cta: "Enter Workspace",
    facts: [
      ["Role:", "Laptop 02 — the ground-station mission-control workspace."],
      ["Predict:", "Collision-risk forecasts from historical CDMs, 48 hours before closest approach."],
      ["Decide:", "Explainable recommendations: manoeuvre assessment, no manoeuvre or human review."],
      ["Validate:", "Digital-twin checks of hypothetical burns; execution needs operator approval."],
    ],
    fallback: drawSimulatorPreview,
  },
};

export const FEATURES: FeatureKey[] = ["mars", "earth"];
export const INTRO_KEY = "orbis.introSeen";

export interface ExperienceOptions {
  playIntro: boolean;
  reducedMotion: boolean;
  onEnter: (route: string) => void;
}

export interface ExperienceHandle {
  enter(route?: string): void;
  destroy(): void;
}

const easeInOutCubic = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const hasFrame = (v: HTMLVideoElement) => v.readyState >= 2 && v.videoWidth > 0;

export function mountExperience(root: HTMLElement, o: ExperienceOptions): ExperienceHandle {
  const $ = <T extends Element>(sel: string) => root.querySelector(sel) as T;
  const bgVideos = [...root.querySelectorAll<HTMLVideoElement>(".background")];
  const preloader = $<HTMLElement>("#preloader");
  const preloaderVideo = $<HTMLVideoElement>("#preloader-video");
  const logo = $<HTMLElement>("#floating-logo");
  const count = $<HTMLElement>("#preloader-count");
  const value = $<HTMLElement>("#preloader-value");
  const skipBtn = $<HTMLButtonElement>("#skip-intro");
  const sceneCanvas = $<HTMLCanvasElement>("#scene-canvas");
  const canvas = $<HTMLCanvasElement>("#portal-canvas");
  const portal = $<HTMLButtonElement>("#portal");
  const portalVideo = $<HTMLVideoElement>("#portal-video");
  const transitionVideo = $<HTMLVideoElement>("#transition-video");
  const list = $<HTMLElement>(".planet-list");
  const title = $<HTMLElement>("#planet-title");
  const facts = $<HTMLElement>("#facts");
  const cta = $<HTMLButtonElement>("#enter-cta");
  const nextName = $<HTMLElement>("#next-name");
  const nextNumber = $<HTMLElement>("#next-number");
  const cursor = $<HTMLElement>(".custom-cursor");
  const orbit = $<HTMLElement>(".cursor-orbit");
  const ctx = canvas.getContext("2d");
  const sctx = sceneCanvas.getContext("2d");
  const body = document.body;

  let disposed = false;
  let current: FeatureKey = "mars";
  let busy = false;
  let leaving = false;
  let rotX = 0, rotY = 0, targetX = 0, targetY = 0;
  let expansion = 0, maskScale = 0, canvasOpacity = 1;
  let transitionActive = false;
  let frozen = false;
  let firstRender = true;
  let portalRadius = 90;
  let raf = 0, cursorRaf = 0, countRaf = 0, last = performance.now();
  const timers = new Set<number>();
  const cleanups: (() => void)[] = [];

  // ---- small async helpers (all cancelled on destroy) ----------------------------------------
  const later = (fn: () => void, ms: number) => {
    const id = window.setTimeout(() => (timers.delete(id), !disposed && fn()), ms);
    timers.add(id);
  };
  const sleep = (ms: number) => new Promise<void>((r) => later(r, ms));
  const nextFrame = () => new Promise<void>((r) => requestAnimationFrame(() => r()));
  const on = <K extends string>(t: EventTarget, ev: K, fn: EventListener, opts?: AddEventListenerOptions) => {
    t.addEventListener(ev, fn, opts);
    cleanups.push(() => t.removeEventListener(ev, fn, opts));
  };
  const waitFor = (el: EventTarget, events: string[], timeout: number) =>
    new Promise<void>((resolve) => {
      let done = false;
      const finish = () => {
        if (done) return;
        done = true;
        events.forEach((e) => el.removeEventListener(e, finish));
        resolve();
      };
      events.forEach((e) => el.addEventListener(e, finish, { once: true }));
      later(finish, timeout);
    });
  const animateValue = (set: (v: number) => void, duration: number) =>
    new Promise<void>((resolve) => {
      const dur = o.reducedMotion ? 1 : duration;
      const t0 = performance.now();
      const step = (now: number) => {
        if (disposed) return resolve();
        const t = Math.min(1, (now - t0) / dur);
        set(easeInOutCubic(t));
        t < 1 ? requestAnimationFrame(step) : resolve();
      };
      requestAnimationFrame(step);
    });
  const safePlay = async (v: HTMLVideoElement) => {
    try {
      await v.play();
      return true;
    } catch {
      return false;
    }
  };
  const retrigger = (el: HTMLElement, cls: string) => {
    el.classList.remove(cls);
    void el.offsetWidth;
    el.classList.add(cls);
  };

  // ---- media -----------------------------------------------------------------------------------
  const setSrc = (v: HTMLVideoElement, src: string) => {
    v.muted = true;
    v.playsInline = true;
    v.preload = "auto";
    if (v.getAttribute("src") !== src) v.src = src;
  };
  setSrc($<HTMLVideoElement>("#mars-background"), ASSETS.MARS_BG);
  setSrc($<HTMLVideoElement>("#earth-background"), ASSETS.TO_EARTH);
  if (o.playIntro) setSrc(preloaderVideo, ASSETS.TO_MARS);
  portalVideo.loop = true;

  // ---- canvas ----------------------------------------------------------------------------------
  function sizeCanvas(c: HTMLCanvasElement, cx: CanvasRenderingContext2D | null) {
    const d = Math.min(window.devicePixelRatio || 1, 2);
    c.width = Math.round(innerWidth * d);
    c.height = Math.round(innerHeight * d);
    c.style.width = `${innerWidth}px`;
    c.style.height = `${innerHeight}px`;
    cx?.setTransform(d, 0, 0, d, 0, 0);
  }
  function resizeCanvas() {
    sizeCanvas(canvas, ctx);
    if (!frozen) sizeCanvas(sceneCanvas, sctx);
    portalRadius = parseFloat(getComputedStyle(portal).borderTopLeftRadius) || 90;
  }

  function drawCover(c: CanvasRenderingContext2D, m: HTMLVideoElement) {
    const mw = m.videoWidth, mh = m.videoHeight;
    if (!mw || !mh || m.readyState < 2) return false;
    const s = Math.max(innerWidth / mw, innerHeight / mh);
    const w = mw * s, h = mh * s;
    c.drawImage(m, (innerWidth - w) / 2, (innerHeight - h) / 2, w, h);
    return true;
  }
  function drawShade(c: CanvasRenderingContext2D) {
    const g = c.createLinearGradient(0, innerHeight * 0.52, 0, innerHeight);
    g.addColorStop(0, "rgba(0,0,0,0)");
    g.addColorStop(1, "rgba(0,0,0,.88)");
    c.fillStyle = g;
    c.fillRect(0, innerHeight * 0.52, innerWidth, innerHeight * 0.48);
  }
  /** True when real footage is visible behind the chrome (otherwise we paint a fallback). */
  function backgroundVisible() {
    if (current === "mars" && o.playIntro && !preloader.hidden && hasFrame(preloaderVideo)) return true;
    const bg = root.querySelector<HTMLVideoElement>(`#${STATES[current].background}`);
    return !!bg && hasFrame(bg);
  }

  function draw(now: number) {
    raf = requestAnimationFrame(draw);
    const dt = Math.min(40, now - last);
    last = now;
    const k = Math.min(1, dt * 0.009);
    rotX += (targetX - rotX) * k;
    rotY += (targetY - rotY) * k;
    if (!ctx) return;
    const W = innerWidth, H = innerHeight, t = now / 1000;
    ctx.clearRect(0, 0, W, H);
    if (frozen) {
      ctx.drawImage(sceneCanvas, 0, 0, W, H);
      drawShade(ctx);
    } else if (body.classList.contains("preload-complete") && !backgroundVisible()) {
      drawHomeBackground(ctx, W, H, t); // offline / media-failure fallback
      drawShade(ctx);
    }

    const r = portal.getBoundingClientRect();
    const e = expansion;
    const rcx = r.left + r.width / 2, rcy = r.top + r.height / 2;
    const cx = rcx + (W / 2 - rcx) * e;
    const cy = rcy + (H / 2 - rcy) * e;
    const scale = e ? 1 : maskScale;
    const w = (r.width + (W - r.width) * e) * scale;
    const h = (r.height + (H - r.height) * e) * scale;
    const rad = portalRadius * (1 - e) * scale;
    const rx = rotX * (1 - e), ry = rotY * (1 - e);
    if (w > 1 && h > 1) {
      ctx.save();
      ctx.beginPath();
      roundedRectPoints(w, h, rad).forEach(([x, y], i) => {
        const [px, py] = project(x, y, rx, ry);
        i ? ctx.lineTo(cx + px, cy + py) : ctx.moveTo(cx + px, cy + py);
      });
      ctx.closePath();
      ctx.globalAlpha = canvasOpacity;
      ctx.clip();
      ctx.fillStyle = "#030303";
      ctx.fillRect(0, 0, W, H);
      if (!drawCover(ctx, transitionActive ? transitionVideo : portalVideo))
        STATES[current].fallback(ctx, W, H, t, { cx: rcx, cy: rcy, w: r.width, h: r.height });
      if (transitionActive) drawShade(ctx);
      ctx.restore();
    }
  }

  // ---- content ---------------------------------------------------------------------------------
  /** Measure the title's width per px of font-size (layout-independent, via canvas text metrics);
   *  CSS (container query units) then fits it to the space beside the facts. */
  const measurer = document.createElement("canvas").getContext("2d");
  function fitTitle() {
    if (!measurer) return;
    const cs = getComputedStyle(title);
    measurer.font = `${cs.fontWeight} 100px ${cs.fontFamily}`;
    const em = measurer.measureText(title.textContent ?? "").width / 100;
    if (em > 0) root.style.setProperty("--title-em", em.toFixed(3));
  }

  function render() {
    const s = STATES[current];
    const n = STATES[s.next];
    root.dataset.planet = current;
    title.textContent = s.title;
    nextName.textContent = n.name;
    nextNumber.textContent = s.number;
    portal.setAttribute("aria-label", `Travel to ${n.name}`);
    cta.textContent = s.cta;
    cta.dataset.route = s.route;

    if (facts) {
      facts.replaceChildren(
        ...s.facts.map(([k, v]) => {
          const div = document.createElement("div");
          div.className = "fact";
          const dt = document.createElement("dt");
          dt.textContent = k;
          const dd = document.createElement("dd");
          dd.textContent = v;
          div.append(dt, dd);
          return div;
        }),
      );
    }
    list.replaceChildren(
      ...FEATURES.map((key) => {
        const span = document.createElement("span");
        span.className = `planet-item${key === current ? " active" : ""}`;
        span.textContent = STATES[key].name;
        return span;
      }),
    );
    if (!firstRender) retrigger(list, "is-switching");
    firstRender = false;
    if (current !== "mars") preloader.hidden = true;
    bgVideos.forEach((v) => {
      const active = v.id === s.background;
      v.classList.toggle("is-visible", active);
      if (active) {
        v.loop = true;
        void safePlay(v);
      } else {
        v.pause();
      }
    });
    if (portalVideo.getAttribute("src") !== s.portal) {
      setSrc(portalVideo, s.portal);
      void safePlay(portalVideo);
    }
    fitTitle();
  }

  const revealMask = () => {
    retrigger(root, "mask-revealing");
    maskScale = 0;
    return animateValue((v) => (maskScale = v), 1050);
  };
  const revealPlanetContent = () => retrigger(root, "content-revealing");

  async function startExperience() {
    void safePlay(portalVideo);
    // Fallback previews cover missing media, so repeat visits don't wait long.
    if (!hasFrame(portalVideo)) await waitFor(portalVideo, ["loadeddata", "canplay", "error"], o.playIntro ? 2500 : 600);
    await revealMask();
    body.classList.add("intro-ready");
    later(revealPlanetContent, 850);
  }

  // ---- preloader -------------------------------------------------------------------------------
  let finished = false;
  function finish() {
    if (finished || disposed) return;
    finished = true;
    cancelAnimationFrame(countRaf);
    value.textContent = "100";
    count.classList.add("is-leaving");
    logo.classList.add("is-docked");
    if (hasFrame(preloaderVideo)) preloader.classList.add("is-background");
    else preloader.hidden = true;
    skipBtn.hidden = true;
    body.classList.add("preload-complete");
    sessionStorage.setItem(INTRO_KEY, "1");
    void startExperience();
    later(() => (count.hidden = true), 750);
    later(() => logo.classList.add("is-settled"), 2000);
  }

  function runPreloader() {
    if (!o.playIntro) {
      // Intro already seen this session (or reduced motion): land directly on the experience.
      root.classList.add("no-intro");
      preloader.hidden = true;
      count.hidden = true;
      skipBtn.hidden = true;
      logo.classList.add("is-docked", "is-settled");
      body.classList.add("preload-complete");
      finished = true;
      void startExperience();
      return;
    }
    const v = preloaderVideo;
    const tick = () => {
      if (v.duration) value.textContent = String(Math.min(99, Math.round((v.currentTime / v.duration) * 100)));
      countRaf = requestAnimationFrame(tick);
    };
    const start = async () => {
      v.playbackRate = Math.max(0.25, v.duration / 3); // whole approach lasts ~3s
      if (await safePlay(v)) tick();
      else finish();
    };
    on(v, "ended", finish);
    on(v, "error", finish);
    if (v.readyState >= 1) void start();
    else on(v, "loadedmetadata", () => void start(), { once: true });
    on(skipBtn, "click", finish);
    later(finish, 9000); // network stall safety: never trap the user in the preloader
  }

  // ---- travel between the two features ---------------------------------------------------------
  async function travel() {
    if (busy || leaving || !finished) return;
    busy = true;
    targetX = targetY = 0;
    const next = STATES[current].next;
    try {
      setSrc(transitionVideo, STATES[current].portal);
      transitionVideo.load();
      root.classList.add("is-loading");
      await waitFor(transitionVideo, ["canplaythrough", "error"], 1600);
      root.classList.remove("is-loading", "content-revealing", "mask-revealing");
      root.classList.add("is-transitioning");
      transitionVideo.currentTime = 0;
      transitionVideo.playbackRate = 1.3;
      canvasOpacity = 1;
      transitionActive = true;
      const playing = await safePlay(transitionVideo);
      await animateValue((v) => (expansion = v), 1100);
      if (playing && !transitionVideo.ended) {
        const remain = ((transitionVideo.duration || 0) - transitionVideo.currentTime) / 1.3;
        await waitFor(transitionVideo, ["ended", "error"], Math.max(500, remain * 1000 + 800));
      }
      if (sctx) {
        sctx.clearRect(0, 0, innerWidth, innerHeight);
        frozen = drawCover(sctx, transitionVideo) || frozen; // hold the arrival frame
      }
      current = next;
      root.classList.add("is-committing");
      render();
      await nextFrame();
      await nextFrame();
      transitionActive = false;
      expansion = 0;
      maskScale = 0;
      canvasOpacity = 1;
      root.classList.remove("is-transitioning", "is-committing");
      const m = revealMask();
      later(revealPlanetContent, 100);
      await m;
      await sleep(450);
      transitionVideo.removeAttribute("src");
      transitionVideo.load();
      busy = false;
    } catch {
      transitionActive = false;
      expansion = 0;
      maskScale = 1;
      canvasOpacity = 1;
      root.classList.remove("is-loading", "is-transitioning", "is-committing");
      busy = false;
    }
  }

  // ---- enter a workspace (navigates; never creates a mission session) -------------------------
  function enter(route = STATES[current].route) {
    if (leaving) return;
    leaving = true;
    busy = true;
    targetX = targetY = 0;
    root.classList.add("is-transitioning", "is-entering");
    let gone = false;
    const go = () => {
      if (gone) return;
      gone = true;
      o.onEnter(route);
    };
    void animateValue((v) => (canvasOpacity = 1 - v), 650).then(go);
    later(go, 1300); // navigation never depends on rendering finishing
  }

  // ---- pointer, tilt, cursor -------------------------------------------------------------------
  const pointer = { x: -100, y: -100 }, orb = { x: -100, y: -100 };
  on(window, "pointermove", ((e: PointerEvent) => {
    if (e.pointerType === "touch") return;
    pointer.x = e.clientX;
    pointer.y = e.clientY;
    cursor.classList.add("is-visible");
    if (busy) return;
    targetY = (e.clientX / innerWidth - 0.5) * 37.4;
    targetX = (e.clientY / innerHeight - 0.5) * -33;
  }) as EventListener);
  on(document, "mouseleave", () => cursor.classList.remove("is-visible"));
  on(document.documentElement, "pointerleave", () => (targetX = targetY = 0));
  for (const el of [portal, cta]) {
    on(el, "pointerenter", () => cursor.classList.add("is-enter"));
    on(el, "pointerleave", () => cursor.classList.remove("is-enter"));
  }
  on(portal, "click", () => void travel());
  on(cta, "click", () => enter());
  on(window, "resize", resizeCanvas);

  function cursorLoop() {
    cursorRaf = requestAnimationFrame(cursorLoop);
    orb.x += (pointer.x - orb.x) * 0.2;
    orb.y += (pointer.y - orb.y) * 0.2;
    cursor.style.transform = `translate3d(${pointer.x}px,${pointer.y}px,0)`;
    orbit.style.translate = `${orb.x - pointer.x}px ${orb.y - pointer.y}px`;
  }

  // ---- boot (spec order) -----------------------------------------------------------------------
  body.classList.add("orbis-home");
  bgVideos.forEach((v) => {
    v.currentTime = 0;
  });
  resizeCanvas();
  render();
  raf = requestAnimationFrame(draw);
  cursorRaf = requestAnimationFrame(cursorLoop);
  runPreloader();
  void document.fonts?.ready.then(() => !disposed && fitTitle());

  return {
    enter,
    destroy() {
      disposed = true;
      cancelAnimationFrame(raf);
      cancelAnimationFrame(cursorRaf);
      cancelAnimationFrame(countRaf);
      timers.forEach(clearTimeout);
      cleanups.forEach((f) => f());
      body.classList.remove("orbis-home", "preload-complete", "intro-ready");
      root.classList.remove("is-loading", "is-transitioning", "is-committing", "is-entering", "mask-revealing", "content-revealing", "no-intro");
      logo.classList.remove("is-docked", "is-settled");
      count.classList.remove("is-leaving");
      preloader.classList.remove("is-background");
      preloader.hidden = count.hidden = skipBtn.hidden = false;
      // Stop decoding/downloading when leaving the homepage.
      [...bgVideos, preloaderVideo, portalVideo, transitionVideo].forEach((v) => {
        v.pause();
        v.removeAttribute("src");
        v.load();
      });
      canvas.width = canvas.height = sceneCanvas.width = sceneCanvas.height = 0;
    },
  };
}
