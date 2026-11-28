// Shared primitives of the API and the .epd page: room kind, points, boxes

export type RoomKind = "living" | "kitchen" | "wet" | "service" | "outdoor";
export type XY = [number, number];
export type XYZ = [number, number, number];
export type Box = [number, number, number, number];
