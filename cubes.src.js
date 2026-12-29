import {
  ACESFilmicToneMapping, AdditiveBlending, BackSide, BoxGeometry, CatmullRomCurve3, CircleGeometry, Color, CylinderGeometry, DataTexture, DirectionalLight, DoubleSide, Group, HemisphereLight, InstancedMesh, LinearFilter,
  Matrix4, Mesh, MeshBasicMaterial, MeshPhysicalMaterial, MeshStandardMaterial, PMREMGenerator, PerspectiveCamera, PlaneGeometry, PointLight, Quaternion, Scene, ShadowMaterial, Sprite, SpriteMaterial,
  SRGBColorSpace, TorusGeometry, TubeGeometry, VSMShadowMap, Vector3, WebGLRenderer
} from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';

const V = (x, y, z) => new Vector3(x, y, z), UP = V(0, 1, 0);

function light(n, alpha) {
  const d = new Uint8Array(n * n * 4).fill(255), t = new DataTexture(d, n, n);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) d[(y * n + x) * 4 + 3] = Math.round(255 * Math.min(1, Math.max(0, alpha((x + .5) / n, (y + .5) / n))));
  t.magFilter = t.minFilter = LinearFilter; t.needsUpdate = true; return t;
}
function fade(r, stops) { for (let k = 1; k < stops.length; k++) if (r <= stops[k][0]) { const [a, u] = stops[k - 1], [b, v] = stops[k]; return u + (v - u) * (r - a) / (b - a); } return 0; }
const HALO = [[0, 1], [.18, .55], [.45, .14], [1, 0]], WASH = [[0, .95], [.16, .6], [.42, .16], [1, 0]], soft = z => 1 / (1 + Math.exp(-1.702 * z));

function flat(geometry, r) {
  const p = geometry.attributes.position, n = geometry.attributes.normal, q = [0, 0, 0];
  for (let i = 0; i < p.count; i++) { q[0] = p.getX(i); q[1] = p.getY(i); q[2] = p.getZ(i); const k = q.findIndex(v => Math.abs(v) > .4999); if (k >= 0 && q.every((v, j) => j === k || Math.abs(v) <= .5001 - r)) n.setXYZ(i, k === 0 ? Math.sign(q[0]) : 0, k === 1 ? Math.sign(q[1]) : 0, k === 2 ? Math.sign(q[2]) : 0); }
  return geometry;
}

function studio(renderer, dark) {
  const s = new Scene(), wall = dark ? .03 : .2;
  s.add(new Mesh(new BoxGeometry(40, 24, 40), new MeshBasicMaterial({ color: new Color(wall, wall, wall * 1.01), side: BackSide })));
  const box = (w, h, x, y, z, k) => { const m = new Mesh(new PlaneGeometry(w, h), new MeshBasicMaterial({ color: new Color(k, k, k), side: DoubleSide })); m.position.set(x, y, z); m.lookAt(0, 0, 0); s.add(m); };
  box(11, 5, -5, 12, -7, dark ? 2.6 : 3.4); box(2.4, 14, -16, 5, 1, dark ? 7 : 7); box(1.8, 14, 16, 5, -1, dark ? 6 : 6); box(9, .9, 0, 4.6, 17, dark ? 1.6 : 2.4);
  const p = new PMREMGenerator(renderer), t = p.fromScene(s, .012).texture; p.dispose(); return t;
}

export function cubes(canvas, { dark = false, still = false } = {}) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.outputColorSpace = SRGBColorSpace; renderer.toneMapping = ACESFilmicToneMapping; renderer.toneMappingExposure = dark ? 1.05 : 1; renderer.shadowMap.enabled = true; renderer.shadowMap.type = VSMShadowMap;
  const scene = new Scene(), camera = new PerspectiveCamera(24, 2, .1, 100), glow = light(128, (u, v) => fade(Math.hypot(u - .5, v - .5) / .5, HALO)), root = new Group(), home = V(0, 0, 0), look = V(0, .3, .1), AIM = V(0, .46, .89).normalize();
  scene.environment = studio(renderer, dark); scene.add(root);
  const sun = new DirectionalLight('#fff', dark ? 1.1 : 2.1); sun.position.set(-4.5, 9, 3.5); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.radius = 9; sun.shadow.blurSamples = 20; sun.shadow.bias = -.0006;
  Object.assign(sun.shadow.camera, { left: -9, right: 9, top: 6, bottom: -6, near: 1, far: 24 }); scene.add(sun, new HemisphereLight('#fff', dark ? '#000' : '#c9cccb', dark ? .12 : .5));
  if (dark) { const pool = new Mesh(new PlaneGeometry(17, 11), new MeshBasicMaterial({ map: glow, color: '#34373a', transparent: true, opacity: .8, depthWrite: false, toneMapped: false })); pool.rotation.x = -Math.PI / 2; pool.position.set(.2, .001, 0); scene.add(pool); }
  const floor = new Mesh(new PlaneGeometry(60, 60), new ShadowMaterial({ opacity: dark ? .55 : .26 })); floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);

  const shell = new MeshPhysicalMaterial({ color: dark ? '#0b0b0c' : '#060606', roughness: .3, metalness: 0, clearcoat: 1, clearcoatRoughness: .07, envMapIntensity: dark ? 1.2 : 1 });
  const rubber = new MeshPhysicalMaterial({ color: dark ? '#d9dbdc' : '#141414', roughness: .45, clearcoat: .5, clearcoatRoughness: .4 });
  const metal = new MeshStandardMaterial({ color: '#d5d8da', metalness: 1, roughness: .22 });
  const hole = new MeshBasicMaterial({ color: '#000' });
  const box = flat(new RoundedBoxGeometry(1, 1, 1, 6, .032), .032), cell = new RoundedBoxGeometry(.074, .014, .074, 2, .006), ring = new TorusGeometry(.082, .021, 14, 36), disc = new CircleGeometry(.075, 28), ferrule = new CylinderGeometry(.052, .06, .15, 24), boot = new CylinderGeometry(.036, .058, .13, 20), core = new CylinderGeometry(.04, .04, .05, 20);
  let live = new Map(), wires = [], tips = [], narrow = false, room = {}, W = 2, H = 1, onPlace = () => {}, frame = 0;

  function leds(group, values, color, on) {
    const m = new InstancedMesh(cell, new MeshBasicMaterial({ toneMapped: false }), 64), M = new Matrix4(), hot = new Color(color), off = new Color(dark ? '#17191a' : '#1b1e1d'), top = Math.max(...values, 0) || 1;
    const dots = [];
    for (let x = 0; x < 8; x++) { const h = on && values[x] > 0 ? Math.max(1, Math.round(values[x] / top * 8)) : 0; for (let y = 0; y < 8; y++) { const k = x * 8 + y, lit = y < h; M.setPosition((x - 3.5) * .098, .5, (3.5 - y) * .098); m.setMatrixAt(k, M); m.setColorAt(k, lit ? hot : off); if (lit) dots.push([x, y]); } }
    group.add(m);
    if (on && dots.length) { const N = 48, S = .055, row = Array.from({ length: 8 }, (_, k) => Array.from({ length: N }, (_, i) => { const a = .109 + k * .0984, p = (i + .5) / N; return soft((p - a) / S) - soft((p - a - .086) / S); })), t = light(N, (u, v) => { const i = Math.floor(u * N), j = Math.floor(v * N); let n = 0; for (const [x, y] of dots) n += row[x][i] * row[y][j]; return n; }), haze = new Mesh(new PlaneGeometry(1, 1), new MeshBasicMaterial({ map: t, color, transparent: true, blending: AdditiveBlending, depthWrite: false, opacity: .4, toneMapped: false })); haze.rotation.x = -Math.PI / 2; haze.position.y = .512; group.add(haze); }
  }

  function jack(group, face, u, v, color, lit, wash = lit) {
    const g = new Group(), r = new Mesh(ring, new MeshPhysicalMaterial({ color: lit ? color : dark ? '#3a3d3e' : '#4a4d4c', roughness: .35, clearcoat: .6, emissive: lit ? color : '#000', emissiveIntensity: lit ? .55 : 0 })), d = new Mesh(disc, hole); d.position.z = -.004; g.add(r, d);
    if (face === 'left') { g.position.set(u, v, .502); } else { g.position.set(.502, v, -u); g.rotation.y = Math.PI / 2; } group.add(g);
    if (wash) { const t = light(96, (x, y) => fade(Math.hypot(x - u - .5, y - v - .5) / .525, WASH)), m = new Mesh(new PlaneGeometry(.94, .94), new MeshBasicMaterial({ map: t, color, transparent: true, blending: AdditiveBlending, depthWrite: false, opacity: .8, toneMapped: false })); if (face === 'left') m.position.z = .5012; else { m.position.x = .5012; m.rotation.y = Math.PI / 2; } group.add(m); g.userData.wash = m; }
    return g;
  }

  function cube(id, { size = 1, yaw = .7, x = 0, z = 0, values = [], color = '#dfffe8', on = true, up }) {
    const g = new Group(), b = new Mesh(box, shell); b.castShadow = b.receiveShadow = true; g.add(b); leds(g, values, color, on); g.scale.setScalar(size); g.rotation.y = -yaw; g.position.set(x, size / 2, z); g.userData = { id, size, up: up ?? z < -.5 }; root.add(g); live.set(id, g); return g;
  }

  function plug(at, dir, color, lit) {
    const g = new Group(), f = new Mesh(ferrule, metal), b = new Mesh(boot, rubber), c = new Mesh(core, new MeshBasicMaterial({ color: lit ? color : '#555', toneMapped: false })); c.position.y = .015; f.position.y = .1; b.position.y = .235; for (const m of [f, b]) m.castShadow = true; g.add(c, f, b); g.position.copy(at); g.quaternion.copy(new Quaternion().setFromUnitVectors(UP, dir)); root.add(g);
    if (lit) { const s = new Sprite(new SpriteMaterial({ map: glow, color, blending: AdditiveBlending, depthWrite: false, transparent: true, opacity: 1, toneMapped: false })); s.scale.setScalar(.34); s.position.copy(at).addScaledVector(dir, .12); root.add(s); const l = new PointLight(color, dark ? .9 : .75, 1.8, 1.8); l.position.copy(at).addScaledVector(dir, .3); root.add(l); g.userData.glow = [s, l]; } return g;
  }

  function cable(points) { const c = new CatmullRomCurve3(points, false, 'centripetal'), m = new Mesh(new TubeGeometry(c, 110, .031, 12), rubber); m.castShadow = true; m.receiveShadow = true; root.add(m); return c; }

  function socket(g, face, u, v = .02) { const s = g.userData.size, p = (face === 'left' ? V(u, v, .5) : V(.5, v, -u)), n = face === 'left' ? V(0, 0, 1) : V(1, 0, 0); g.updateMatrixWorld(); return { at: p.applyMatrix4(g.matrixWorld), dir: n.applyQuaternion(g.quaternion).normalize(), s }; }

  const lie = .034, reach = (o, d, y) => { const p = o.at.clone().addScaledVector(o.dir, d); p.y = Math.max(lie, y); return p; };

  function wire(a, b, sway, z) {
    const back = z < 0, side = b.at.x < a.at.x ? -1 : 1, k = narrow ? .5 : back ? .62 : Math.min(1, Math.max(.45, a.at.distanceTo(b.at) / 3.1)), down = o => [reach(o, .3, o.at.y), reach(o, .3 + .28 * k, o.at.y * .78), reach(o, .3 + .56 * k, o.at.y * .24), reach(o, .3 + .95 * k, lie)], A = down(a), B = down(b);
    if (back && !narrow) return cable([...A, V(side * 1.62, lie, .72), V(side * 1.66, lie, .12), V(side * 1.5, lie, -.5), ...B.slice(0, 3).reverse()]);
    const m1 = A[3].clone().lerp(B[3], .33), m2 = A[3].clone().lerp(B[3], .67); m1.z += narrow ? .5 : sway; m2.z += narrow ? .62 : sway * .55; if (narrow) { m1.x -= side * .28; m2.x -= side * .1; } m1.y = m2.y = lie; return cable([...A, m1, m2, ...B.reverse()]);
  }

  function loose(a, end, sway, z) {
    const h = a.at.y, side = a.at.x < end.x ? 1 : -1, stop = end.clone(); stop.y = .07; const A = [reach(a, .3, h), reach(a, .5, h * .78), reach(a, .68, h * .24), reach(a, .92, lie)], way = z < 0 ? [V(side * 1.62, lie, .78), V(side * 1.78, lie, .2)] : [A[3].clone().lerp(stop, .5).add(V(0, 0, sway))], near = way[way.length - 1].clone().lerp(stop, .72); for (const p of [...way, near]) p.y = lie; const tip = stop.clone().sub(near).normalize(); tips.push(stop);
    return { c: cable([...A, ...way, near, stop]), tip, stop };
  }

  function clear() { root.traverse(o => { if (o.isMesh || o.isSprite) { if (![box, cell, ring, disc, ferrule, boot, core].includes(o.geometry)) o.geometry?.dispose(); if (![shell, rubber, metal, hole].includes(o.material)) { o.material.map && o.material.map !== glow && o.material.map.dispose(); o.material.dispose(); } } }); root.clear(); live = new Map(); wires = []; tips = []; }

  const SPOTS = { 1: [[2.85, .3]], 2: [[-2.4, .85], [2.4, .85]], 3: [[-2.45, .85], [2.35, 1.05], [2.05, -1.8]], 4: [[-2.5, 1], [2.4, 1.15], [-1.95, -1.75], [2.15, -1.8]], 5: [[-2.7, 1], [2.6, 1.15], [-2.35, -1.5], [2.5, -1.6], [.2, -2.6]], 6: [[-2.7, 1], [2.65, 1.15], [-2.8, -1.1], [2.85, -1], [-1.2, -2.6], [1.5, -2.6]] };
  const NARROW = { 1: [[1.75, .2]], 2: [[-1.5, 1.4], [1.5, 1.4]], 3: [[-1.5, 1.4], [1.5, 1.4], [1.4, -1.75]], 4: [[-1.5, 1.45], [1.5, 1.45], [-1.45, -1.7], [1.45, -1.7]], 5: [[-1.4, 1.4], [1.4, 1.4], [-1.5, -1.3], [1.5, -1.3], [0, -2.5]], 6: [[-1.4, 1.4], [1.4, 1.4], [-1.55, -1], [1.55, -1], [-.8, -2.6], [.8, -2.6]] };
  const FAN = { 1: [[2.3, .5]], 2: [[1.75, 1.45], [2.6, -1.15]], 3: [[1.15, 2.05], [3, .5], [1.95, -1.75]], 4: [[.85, 2.1], [2.75, 1.45], [3.35, -.55], [1.75, -1.9]], 5: [[.7, 2.15], [2.45, 1.85], [3.75, .5], [3.1, -1.15], [1.55, -2]], 6: [[.7, 2.15], [2.3, 1.95], [3.75, 1], [3.75, -.65], [2.6, -1.85], [1.15, -2.1]] };
  const YAW = [.62, .86, .5, .95, .7, .8];

  function show(spec, where) {
    clear(); room = { l: 12, r: 12, t: 48, b: 52, ...where }; narrow = (W - room.l - room.r) / (H - room.t - room.b) < 1.5; const fan = spec.layout === 'fan', items = spec.items.slice(0, 6), n = Math.max(1, items.length), spots = (fan ? FAN : narrow ? NARROW : SPOTS)[n], k0 = narrow && fan ? .78 : 1, big = narrow ? (fan ? 1.35 : 1.25) : fan ? 1.75 : 1.5, small = narrow ? .8 : .96;
    const mid = cube(spec.center.id, { size: big, yaw: fan ? .5 : .74, x: fan ? -1.35 * k0 : 0, values: spec.center.values, color: spec.center.color || '#d8ffe4', on: spec.center.on !== false });
    const sides = { left: [], right: [] }; items.forEach((it, i) => { const [x, z] = spots[i]; sides[!fan && x < 0 ? 'left' : 'right'].push({ it, x: x * k0, z: z * k0, i }); });
    for (const [face, list] of Object.entries(sides)) list.sort((p, q) => q.z - p.z).forEach((o, k) => {
      const { it, x, z, i } = o, on = it.state !== 'off', live1 = it.state === 'live' && !it.dim, color = it.color, two = fan && list.length > 3, cols = two ? Math.ceil(list.length / 2) : list.length, step = cols > 1 ? Math.min(.4, .78 / cols) : 0, u = ((two ? k % cols : k) - (cols - 1) / 2) * step * (face === 'left' ? -1 : 1), v = two ? (k < cols ? .16 : -.2) : -.06;
      const c = cube(it.id, { size: small, yaw: fan ? [1.02, .98, .86, .95, .9, 1][i] : YAW[i], x, z, values: it.values, color: it.led || color, on: on && !it.dim, up: it.up }), theirs = fan ? 'left' : face === 'left' ? 'right' : 'left', w = -.06;
      jack(mid, face, u, v, color, on, live1); const a = socket(mid, face, u, v); jack(c, theirs, 0, w, color, on, live1); const b = socket(c, theirs, 0, w); const gap = Math.min(.23, .8 / (it.dots || [1]).length); (it.dots || []).forEach((p, m) => jack(c, face, (m - (it.dots.length - 1) / 2) * gap, w, p.color, p.on && !it.dim, false).scale.setScalar(gap * 3.2));
      const glows = [plug(a.at, a.dir, color, live1)]; if (on) { glows.push(plug(b.at, b.dir, color, live1)); wires.push({ curve: wire(a, b, .3 + k * .2, fan ? 1 : z), color, live: live1, id: it.id }); }
      else { const l = loose(a, b.at.clone().addScaledVector(b.dir, z < 0 && !fan ? .5 : .62), .35 + k * .2, fan ? 1 : z); plug(l.stop.clone().addScaledVector(l.tip, .3), l.tip.clone().negate(), color, false); }
      c.userData.glows = glows;
    });
    for (let k = 0; k < (spec.spare || 0); k++) {
      const u = k ? .2 : -.2, m = narrow ? .6 : 1; jack(mid, 'left', u, -.06, '#888', false); const a = socket(mid, 'left', u, -.06), h = a.at.y, floor = (k ? [[-.62, 1.9], [-.98, 2.42], [-1.62, 2.62], [-2.2, 2.5]] : [[-1.62, 1.32], [-2.15, 1.66], [-2.78, 1.62], [-3.25, 1.3]]).map(([x, z]) => V(x * m, lie, z)), end = floor[3]; end.y = .07; tips.push(end);
      cable([reach(a, .3, h), reach(a, .5, h * .78), reach(a, .68, h * .24), ...floor]); plug(a.at, a.dir, '#888', false); const tip = end.clone().sub(floor[2]).normalize(); plug(end.clone().addScaledVector(tip, .3), tip.negate(), '#888', false);
    }
    view(); draw(); place();
  }

  function spot(p) { p.project(camera); return [(p.x + 1) / 2 * W, (1 - p.y) / 2 * H]; }
  function corners(g) { const out = []; for (const x of [-.5, .5]) for (const y of [-.5, .5]) for (const z of [-.5, .5]) out.push(spot(V(x, y, z).applyMatrix4(g.matrixWorld))); return out; }
  function span(pts) { const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; }
  function view() {
    look.set(0, 0, 0); for (const g of live.values()) look.addScaledVector(g.position, 1 / live.size); look.y = .3; camera.aspect = W / H; camera.clearViewOffset(); root.updateMatrixWorld(true); let far = 12, box;
    for (let i = 0; i < 7; i++) { camera.position.copy(look).addScaledVector(AIM, far); camera.lookAt(look); camera.updateProjectionMatrix(); camera.updateMatrixWorld(); box = span([...[...live.values()].flatMap(corners), ...tips.map(t => spot(t.clone()))]); if (i < 6) far = Math.max(narrow ? 7 : 8.4, far * Math.max((box[2] - box[0]) / (W - room.l - room.r), (box[3] - box[1]) / (H - room.t - room.b))); }
    camera.setViewOffset(W, H, Math.round((box[0] + box[2] - room.l - W + room.r) / 2), Math.round((box[1] + box[3] - room.t - H + room.b) / 2), W, H); camera.updateMatrixWorld(); home.copy(camera.position);
  }
  function place() { const out = {}; for (const [id, g] of live) { const b = span(corners(g)); out[id] = { x: b[0], y: b[1], w: b[2] - b[0], h: b[3] - b[1], back: g.userData.up, face: [[-.5, .5, .5], [.5, .5, .5], [.5, -.5, .5], [-.5, -.5, .5]].map(q => spot(V(...q).multiplyScalar(1.002).applyMatrix4(g.matrixWorld))), s: g.userData.size }; } onPlace(out); }
  function draw() { root.updateMatrixWorld(true); renderer.render(scene, camera); }
  function resize() { W = canvas.clientWidth || 2; H = canvas.clientHeight || 1; renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.setSize(W, H, false); }
  function tween(ms, step, done) { if (still) { step(1); draw(); done?.(); return; } const t0 = performance.now(), my = ++frame, tick = t => { if (my !== frame) return; const k = Math.min(1, (t - t0) / ms); step(k); draw(); k < 1 ? requestAnimationFrame(tick) : done?.(); }; requestAnimationFrame(tick); }
  function focus(id) { for (const [k, g] of live) for (const p of g.userData.glows || []) if (p.userData.glow) { const [s, l] = p.userData.glow, on = k === id; s.scale.setScalar(on ? .62 : .34); l.intensity = (dark ? .9 : .75) * (on ? 2.4 : 1); } draw(); }
  function pulse() { const on = wires.filter(w => w.live); if (still || !on.length) return; const dots = on.map(w => { const s = new Sprite(new SpriteMaterial({ map: glow, color: w.color, blending: dark ? AdditiveBlending : undefined, transparent: true, depthWrite: false, toneMapped: false })); s.scale.setScalar(.42); root.add(s); return s; }); tween(1100, k => { const e = k < .5 ? 2 * k * k : 1 - (2 - 2 * k) ** 2 / 2; dots.forEach((s, i) => { on[i].curve.getPointAt(1 - e, s.position); s.position.y += .05; s.material.opacity = Math.sin(Math.PI * Math.min(1, k * 1.05)); }); }, () => { for (const s of dots) { root.remove(s); s.material.dispose(); } draw(); }); }
  function enter(id, done) { const g = live.get(id); if (!g || still) return done(); const from = home.clone(), at = g.getWorldPosition(V(0, 0, 0)), to = at.clone().add(home.clone().sub(at).multiplyScalar(.42)), aim = look.clone(); tween(360, k => { const e = 1 - (1 - k) ** 3; camera.position.lerpVectors(from, to, e); camera.lookAt(aim.clone().lerp(at, e)); }, done); }
  resize();
  return { show, draw, resize, focus, pulse, enter, on(fn) { onPlace = fn; }, stop() { frame++; } };
}
