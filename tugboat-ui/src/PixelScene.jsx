import { useEffect, useRef } from "react";
import { buildScene } from "./pixel.js";

/* A pixel-art harbor behind a page area. kind: "hero", "band" or "footer".
   safeRef: an element (such as the hero text) that the tall parts of the picture keep clear of.
   label: a description for screen readers; without one the picture is decoration and hidden. */
export default function PixelScene({ kind, safeRef, label }) {
  const box = useRef(null);
  const cv = useRef(null);

  useEffect(() => {
    const el = box.current;
    const canvas = cv.current;
    const ctx = canvas.getContext("2d");
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const t0 = performance.now();
    let scene = null;
    let img = null;
    let px = null;
    let safe = null;
    let raf = 0;
    let queued = 0;
    let last = 0;
    let shown = true;

    const paint = now => {
      scene.render(motion.matches ? scene.still : (now - t0) / 1000, px);
      ctx.putImageData(img, 0, 0);
    };
    // About 12 frames a second: enough for pixel art, and cheap.
    const tick = now => {
      raf = requestAnimationFrame(tick);
      if (now - last >= 80) {
        last = now;
        paint(now);
      }
    };
    const run = () => {
      cancelAnimationFrame(raf);
      raf = 0;
      if (!scene) return;
      paint(performance.now());
      if (shown && !motion.matches) raf = requestAnimationFrame(tick);
    };
    const setup = () => {
      queued = 0;
      const b = el.getBoundingClientRect();
      if (b.width < 2 || b.height < 2) return;
      // A whole number of device pixels per scene pixel keeps every pixel the same size.
      const dpr = window.devicePixelRatio || 1;
      const pd = Math.max(1, Math.round(Math.min(6, Math.max(2, Math.round(b.width / 360))) * dpr));
      const unit = pd / dpr;
      const W = Math.ceil(b.width / unit);
      const H = Math.ceil(b.height / unit);
      const s = safeRef && safeRef.current;
      if (s && getComputedStyle(s).position !== "fixed") {
        const r = s.getBoundingClientRect();
        const top = kind === "footer" ? b.top : b.bottom - H * unit; // the canvas is pinned to the top of the footer, to the bottom elsewhere
        safe = { right: Math.ceil((r.right - b.left) / unit), bottom: Math.ceil((r.bottom - top) / unit) };
      }
      canvas.width = W;
      canvas.height = H;
      canvas.style.width = W * unit + "px";
      canvas.style.height = H * unit + "px";
      img = ctx.createImageData(W, H);
      px = new Uint32Array(img.data.buffer);
      scene = buildScene(kind, W, H, safe);
      run();
    };

    const ro = new ResizeObserver(() => {
      if (!queued) queued = requestAnimationFrame(setup);
    });
    ro.observe(el);
    if (safeRef && safeRef.current) ro.observe(safeRef.current);
    const io = new IntersectionObserver(([e]) => {
      shown = e.isIntersecting;
      run();
    });
    io.observe(el);
    motion.addEventListener("change", run);
    return () => {
      ro.disconnect();
      io.disconnect();
      motion.removeEventListener("change", run);
      cancelAnimationFrame(raf);
      cancelAnimationFrame(queued);
    };
  }, [kind, safeRef]);

  const a11y = label ? { role: "img", "aria-label": label } : { "aria-hidden": "true" };
  return (
    <div className={"pix pix-" + kind} ref={box} {...a11y}>
      <canvas ref={cv} />
    </div>
  );
}
