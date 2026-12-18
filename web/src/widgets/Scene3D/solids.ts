// Shapes of the scene's objects on a wall and on the ceiling. Mechanisms look like the real ones:
// a socket is a square plate with a round recess and two contacts, a switch an upright rectangle
// with one or two keys; a thin rim around the plate keeps the colour of the circuit
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import type { ScenePoint, XY, XYZ } from "@/shared/types";

// Flat against a wall, a disc on the ceiling
export const flat = (inward: XY, w: number, d: number, h: number) =>
  (Math.abs(inward[0]) > Math.abs(inward[1]) ? new THREE.BoxGeometry(d, w, h) : new THREE.BoxGeometry(w, d, h));
export const disc = () => new THREE.CylinderGeometry(60, 60, 20, 24).rotateX(Math.PI / 2);

// A round plate on a wall: the axis looks into the room
export const puck = (inward: XY, r: number, d: number, segments: number) =>
  new THREE.CylinderGeometry(r, r, d, segments).rotateZ(Math.abs(inward[0]) > Math.abs(inward[1]) ? Math.PI / 2 : 0);

// Mechanism sizes, mm. Own axes: x along the wall, y up, z into the room. A plate is a little
// narrower than the post pitch (frames.py: 71), so the posts of one frame stand side by side
const PLATE_W = 70, SWITCH_H = 110, RIM = 4;
const BACK = -12, RIM_TOP = 4, FACE = 12, KEY_TOP = 17;  // depths: the rim's back and front, the face, the keys
const RECESS_R = 21, RECESS_FLOOR = 5;  // shallower than real: both contacts stay visible from the isometry
const CONTACT_R = 4, CONTACT_STEP = 19;  // two round contacts, 19 mm apart (wider than real: readable from afar)
const KEY_GAP = 3;
const SEGMENTS = 32;
const PLASTIC = "#f7f6f2", KEY = "#ffffff", RECESS = "#d3d1ca", CONTACT = "#3a3835";

const SOCKETS = new Set(["socket", "data", "tv"]);
const SWITCHES = new Set(["switch", "pass_switch", "cross_switch"]);

// A part in one colour: not indexed, so that boxes and extrusions merge into one geometry
function part(geo: THREE.BufferGeometry, color: string): THREE.BufferGeometry {
  const out = geo.index ? geo.toNonIndexed() : geo;
  const c = new THREE.Color(color), n = out.getAttribute("position").count;
  out.setAttribute("color", new THREE.Float32BufferAttribute(Array.from({ length: n }, () => [c.r, c.g, c.b]).flat(), 3));
  return out;
}

const box = (w: number, h: number, z0: number, z1: number, x = 0) =>
  new THREE.BoxGeometry(w, h, z1 - z0).translate(x, 0, (z0 + z1) / 2);
const round = (r: number, z: number, x = 0) => new THREE.CircleGeometry(r, SEGMENTS).translate(x, 0, z);

function circle(r: number): THREE.Path {
  return new THREE.Path().absarc(0, 0, r, 0, Math.PI * 2, true) as THREE.Path;
}

// A square frame around a round hole
function pierced(side: number, z0: number, z1: number): THREE.BufferGeometry {
  const h = side / 2;
  const s = new THREE.Shape([[-h, -h], [h, -h], [h, h], [-h, h]].map(([x, y]) => new THREE.Vector2(x, y)));
  s.holes.push(circle(RECESS_R));
  return new THREE.ExtrudeGeometry(s, { depth: z1 - z0, bevelEnabled: false, curveSegments: SEGMENTS }).translate(0, 0, z0);
}

function socketParts(type: string, color: string): THREE.BufferGeometry[] {
  const inner = PLATE_W - 2 * RIM;
  if (type === "data") {  // internet: a rectangular jack
    return [part(box(PLATE_W, PLATE_W, BACK, RIM_TOP), color), part(box(inner, inner, RIM_TOP, FACE), PLASTIC),
            part(box(20, 16, FACE, FACE + 2), CONTACT)];
  }
  if (type === "tv") {  // TV: one round coaxial jack
    return [part(box(PLATE_W, PLATE_W, BACK, RIM_TOP), color), part(box(inner, inner, RIM_TOP, FACE), PLASTIC),
            part(round(12, FACE + 2), RECESS), part(round(5, FACE + 4), CONTACT)];
  }
  return [
    part(box(PLATE_W, PLATE_W, BACK, RIM_TOP), color),
    part(pierced(inner, RIM_TOP, FACE), PLASTIC),
    part(round(RECESS_R, RECESS_FLOOR), RECESS),
    ...[-1, 1].map((k) => part(round(CONTACT_R, RECESS_FLOOR + 2, (k * CONTACT_STEP) / 2), CONTACT)),
  ];
}

function switchParts(keys: number, color: string): THREE.BufferGeometry[] {
  const w = PLATE_W - 2 * RIM, h = SWITCH_H - 2 * RIM;
  const field = w - 2 * KEY_GAP, key = (field - KEY_GAP * (keys - 1)) / keys;
  return [
    part(box(PLATE_W, SWITCH_H, BACK, RIM_TOP), color),
    part(box(w, h, RIM_TOP, FACE), RECESS),
    ...Array.from({ length: keys }, (_, k) =>
      part(box(key, h - 2 * KEY_GAP, FACE, KEY_TOP, -field / 2 + key / 2 + k * (key + KEY_GAP)), KEY)),
  ];
}

export interface PointSolid {
  geo: THREE.BufferGeometry;  // around the point's pos
  painted: boolean;           // the colours are in the geometry (vertex colours)
}

// Sockets and switches by their posts; the rest of the wall points stay square plates
export function pointSolid(p: Pick<ScenePoint, "type" | "inward" | "color" | "pos" | "posts" | "keys">): PointSolid {
  if (!p.inward) return { geo: disc(), painted: false };
  const shift = (at: XYZ) => [at[0] - p.pos[0], at[1] - p.pos[1], at[2] - p.pos[2]] as const;
  const posts = p.posts?.length ? p.posts : [p.pos];
  if (!SOCKETS.has(p.type) && !SWITCHES.has(p.type)) {
    return { geo: flat(p.inward, PLATE_W, 25, PLATE_W).translate(...shift(posts[0])), painted: false };
  }
  const z = new THREE.Vector3(p.inward[0], p.inward[1], 0).normalize();
  const y = new THREE.Vector3(0, 0, 1);
  const turn = new THREE.Matrix4().makeBasis(y.clone().cross(z), y, z);
  const geo = mergeGeometries(posts.flatMap((at) =>
    (SWITCHES.has(p.type) ? switchParts(p.keys ?? 1, p.color) : socketParts(p.type, p.color))
      .map((g) => g.applyMatrix4(turn).translate(...shift(at)))));
  return { geo, painted: true };
}
