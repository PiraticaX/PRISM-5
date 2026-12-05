import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { tokenStore } from "../api/client";

/** Synthetic 3D environment: fictional terrain heightmap from the backend, own-ship at its simulated reference position,
 *  neutral synthetic traffic, visibility as fog, time of day as sky light. Rendering only — no data is generated here. */
export function Environment3D({ frame, terrainId }: { frame: any; terrainId?: string }) {
  const host = useRef<HTMLDivElement>(null);
  const st = useRef<any>({});
  const [err, setErr] = useState<string | null>(null);
  const [view, setView] = useState<"chase" | "top">("chase");
  const tid = terrainId ?? frame?.environment?.configured?.terrain ?? "FT-HIGHLANDS-01";

  useEffect(() => {
    const el = host.current!;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true }); }
    catch { setErr("WebGL is not available in this browser; the 3D environment view cannot be rendered. All instrument data remains available on the PFD and MFD."); return; }
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio));
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(60, 1, 20, 120000);
    const hemi = new THREE.HemisphereLight(0xdfe6dc, 0x303833, 1.4); scene.add(hemi);
    const sun = new THREE.DirectionalLight(0xffffff, 1.2); sun.position.set(20000, 30000, 10000); scene.add(sun);
    scene.fog = new THREE.Fog(0x9aa5a8, 2000, 40000);
    const own = new THREE.Group();
    const body = new THREE.Mesh(new THREE.ConeGeometry(18, 90, 8), new THREE.MeshStandardMaterial({ color: 0xd9ad54, emissive: 0x3a2a10 }));
    body.rotation.x = -Math.PI / 2; own.add(body);
    const wing = new THREE.Mesh(new THREE.BoxGeometry(110, 4, 22), new THREE.MeshStandardMaterial({ color: 0xd9ad54 })); wing.position.z = 8; own.add(wing);
    scene.add(own);
    const traffic = new THREE.Group(); scene.add(traffic);
    st.current = { renderer, scene, camera, own, traffic, hemi, sun };
    const resize = () => { const w = el.clientWidth, h = el.clientHeight; renderer.setSize(w, h); camera.aspect = w / Math.max(1, h); camera.updateProjectionMatrix(); };
    const ro = new ResizeObserver(resize); ro.observe(el); resize();
    let raf = 0; const loop = () => { renderer.render(scene, camera); raf = requestAnimationFrame(loop); }; loop();
    return () => { cancelAnimationFrame(raf); ro.disconnect(); renderer.dispose(); el.removeChild(renderer.domElement); };
  }, []);

  // terrain
  useEffect(() => {
    const s = st.current; if (!s.scene) return;
    let cancelled = false;
    fetch(`/api/terrain/${tid}/heightmap`, { headers: { Authorization: `Bearer ${tokenStore.get()}` } }).then(async (r) => {
      if (!r.ok) throw new Error(`Terrain unavailable (HTTP ${r.status})`);
      const grid = +(r.headers.get("X-Grid") ?? 193), ext = +(r.headers.get("X-Extent-M") ?? 80000);
      const hm = new Float32Array(await r.arrayBuffer());
      if (cancelled) return;
      const g = new THREE.PlaneGeometry(ext, ext, grid - 1, grid - 1);
      g.rotateX(-Math.PI / 2);
      const pos = g.attributes.position as THREE.BufferAttribute;
      const colors = new Float32Array(pos.count * 3);
      let lo = Infinity, hi = -Infinity; hm.forEach((v) => { lo = Math.min(lo, v); hi = Math.max(hi, v); });
      for (let i = 0; i < pos.count; i++) {
        // plane vertex order: rows from +z (north) to -z; our heightmap row 0 = y = -ext/2 (south)
        const row = grid - 1 - Math.floor(i / grid), col = i % grid;
        const h = hm[row * grid + col]; pos.setY(i, h);
        const t = (h - lo) / Math.max(1, hi - lo);
        const c = h <= 0 ? [0.16, 0.22, 0.26] : [0.20 + 0.45 * t, 0.25 + 0.40 * t, 0.18 + 0.40 * t];
        colors.set(c, i * 3);
      }
      g.setAttribute("color", new THREE.BufferAttribute(colors, 3));
      g.computeVertexNormals();
      if (s.terrain) { s.scene.remove(s.terrain); s.terrain.geometry.dispose(); }
      s.terrain = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ vertexColors: true }));
      s.scene.add(s.terrain);
      const grid3 = new THREE.GridHelper(ext, 16, 0x303833, 0x303833); grid3.position.y = lo - 1; s.scene.add(grid3);
    }).catch((e) => setErr(String(e.message ?? e)));
    return () => { cancelled = true; };
  }, [tid]);

  // per-frame update
  useEffect(() => {
    const s = st.current; if (!s.scene || !frame) return;
    const p = frame.position; const hdg = frame.instruments?.HDG?.value; const pitch = frame.instruments?.PITCH?.value ?? 0; const roll = frame.instruments?.ROLL?.value ?? 0;
    if (p && p.x_m != null && p.y_m != null && p.alt_m != null) {
      s.own.position.set(p.x_m, p.alt_m, -p.y_m);
      if (hdg != null) s.own.rotation.set(0, 0, 0), s.own.rotateY(-(hdg * Math.PI) / 180 + Math.PI), s.own.rotateX((pitch * Math.PI) / 180), s.own.rotateZ((-roll * Math.PI) / 180);
      const h = ((hdg ?? 0) * Math.PI) / 180;
      if (view === "chase") { s.camera.position.set(p.x_m - Math.sin(h) * 600, p.alt_m + 160, -p.y_m + Math.cos(h) * 600); s.camera.lookAt(p.x_m + Math.sin(h) * 800, p.alt_m, -p.y_m - Math.cos(h) * 800); }
      else { s.camera.position.set(p.x_m, p.alt_m + 14000, -p.y_m + 1); s.camera.lookAt(p.x_m, 0, -p.y_m); }
    }
    // visibility → fog (observed visibility if valid, else configured)
    const vis = frame.environment?.observed?.VIS?.value ?? frame.environment?.configured?.visibility_km;
    if (vis != null) { (s.scene.fog as THREE.Fog).far = Math.max(800, vis * 1000 * 1.6); (s.scene.fog as THREE.Fog).near = Math.min(vis * 1000 * 0.5, vis * 400); }
    const tod = frame.environment?.configured?.time_of_day_h ?? 12;
    const day = Math.max(0.08, Math.sin(((tod - 6) / 12) * Math.PI));
    const sky = new THREE.Color().setRGB(0.12 + 0.48 * day, 0.14 + 0.52 * day, 0.16 + 0.56 * day);
    s.scene.background = sky; (s.scene.fog as THREE.Fog).color = sky; s.hemi.intensity = 0.4 + 1.1 * day; s.sun.intensity = 0.2 + 1.0 * day;
    // traffic (neutral, synthetic civil traffic)
    while (s.traffic.children.length > (frame.traffic?.length ?? 0)) s.traffic.remove(s.traffic.children[s.traffic.children.length - 1]);
    (frame.traffic ?? []).forEach((t: any, i: number) => {
      let m = s.traffic.children[i] as THREE.Mesh;
      if (!m) { m = new THREE.Mesh(new THREE.OctahedronGeometry(40), new THREE.MeshBasicMaterial({ color: 0xe1e6dc, wireframe: true })); s.traffic.add(m); }
      m.position.set(t.x_m, t.alt_m ?? p?.alt_m ?? 0, -t.y_m);
    });
  }, [frame, view]);

  const obs = frame?.environment?.observed ?? {};
  return (
    <div style={{ position: "relative", width: "100%", height: "100%", minHeight: 220 }}>
      <div ref={host} style={{ position: "absolute", inset: 0 }} aria-label="Synthetic 3D environment view" role="img" />
      {err && <div className="err" style={{ position: "absolute", left: 8, right: 8, top: 8 }}><b>✕ ENVIRONMENT VIEW</b> {err}</div>}
      <div style={{ position: "absolute", left: 8, bottom: 8, background: "rgba(16,19,16,.8)", padding: "4px 8px", fontFamily: "var(--font-mono)", fontSize: 11 }}>
        {tid} · FICTIONAL TERRAIN · VIS {obs.VIS?.value != null ? `${obs.VIS.value.toFixed(1)} km` : "UNAVAILABLE"} · OAT {obs.OAT?.value != null ? `${obs.OAT.value.toFixed(1)} °C` : "UNAVAILABLE"} · TRAFFIC {frame?.traffic?.length ?? 0} (neutral synthetic)
      </div>
      <div style={{ position: "absolute", right: 8, top: 8 }} className="row">
        <button className={`btn sm ${view === "chase" ? "on" : ""}`} onClick={() => setView("chase")}>Chase</button>
        <button className={`btn sm ${view === "top" ? "on" : ""}`} onClick={() => setView("top")}>Top-down</button>
      </div>
    </div>
  );
}
