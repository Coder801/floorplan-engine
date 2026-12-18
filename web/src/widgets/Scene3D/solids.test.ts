import * as THREE from "three";
import { describe, expect, it } from "vitest";
import type { XY, XYZ } from "@/shared/types";
import { pointSolid } from "./solids";

const POS: XYZ = [1000, 2000, 300];
const solid = (type: string, inward: XY | null, extra: { posts?: XYZ[]; keys?: number } = {}) =>
  pointSolid({ type, inward, pos: POS, color: "#4c78a8", ...extra });

const size = (geo: THREE.BufferGeometry) => {
  geo.computeBoundingBox();
  return geo.boundingBox!.getSize(new THREE.Vector3()).toArray().map((v) => Math.round(v));
};

// Vertices of one colour: how much of the front is painted with it
const colors = (geo: THREE.BufferGeometry) => {
  const c = geo.getAttribute("color");
  return new Set(Array.from({ length: c.count }, (_, i) =>
    `#${new THREE.Color(c.getX(i), c.getY(i), c.getZ(i)).getHexString()}`));
};

// Is there a surface in front of the wall at (x along the wall, z up), and how far from the point
const depthAt = (geo: THREE.BufferGeometry, x: number, z: number) => {
  const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial());
  const hit = new THREE.Raycaster(new THREE.Vector3(x, 100, z), new THREE.Vector3(0, -1, 0)).intersectObject(mesh)[0];
  return hit && Math.round(hit.point.y)
};

describe("pointSolid", () => {
  it.each(["socket", "data", "tv"])("%s — квадратная накладка на стене", (type) => {
    const [dx, dy, dz] = size(solid(type, [1, 0]).geo);
    expect([dy, dz]).toEqual([70, 70]);
    expect(dx).toBeLessThan(40);
    expect(size(solid(type, [0, -1]).geo)[0]).toBe(70);
  });

  it("розетка: круглое углубление с двумя контактами, ободок цвета группы", () => {
    const { geo, painted } = solid("socket", [0, 1]);
    expect(painted).toBe(true);
    expect(colors(geo)).toContain("#4c78a8");
    expect(depthAt(geo, 27, 1)).toBe(12);     // the face
    expect(depthAt(geo, 1, 14)).toBe(5);      // the recess floor
    expect(depthAt(geo, 9.5, 1)).toBe(7);     // the contacts
    expect(depthAt(geo, -9.5, 1)).toBe(7);
  });

  it("выключатель — вертикальный прямоугольник с клавишами", () => {
    expect(size(solid("switch", [0, 1]).geo)).toEqual([70, 29, 110]);
    const one = solid("pass_switch", [0, 1]).geo, two = solid("switch", [0, 1], { keys: 2 }).geo;
    expect(depthAt(one, 0.5, 1)).toBe(17);    // one key over the whole plate
    expect(depthAt(two, 0.5, 1)).toBe(12);    // the gap between two keys
    expect(depthAt(two, 14, 1)).toBe(17);
    expect(depthAt(two, -14, 1)).toBe(17);
    // An intermediate switch is a switch with one key, as a pass switch
    expect(size(solid("cross_switch", [0, 1]).geo)).toEqual([70, 29, 110]);
    expect(depthAt(solid("cross_switch", [0, 1]).geo, 0.5, 1)).toBe(17);
  });

  it("блок — механизмы по постам рядом, у наклонной стены — вдоль неё", () => {
    const posts: XYZ[] = [[964.5, 2000, 300], [1035.5, 2000, 300]];
    expect(size(solid("socket", [0, 1], { posts }).geo)).toEqual([141, 24, 70]);
    const [dx, dy] = size(solid("socket", [Math.SQRT1_2, Math.SQRT1_2]).geo);
    expect(dx).toBe(dy);
  });

  it("вывод остаётся простой накладкой, на потолке — диск", () => {
    expect(solid("outlet", [0, 1]).painted).toBe(false);
    expect(size(solid("light", null).geo)).toEqual([120, 120, 20]);
  });
});
