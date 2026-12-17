import { describe, expect, it } from "vitest";
import {
  addFiles, autoOpenOf, canSend, failureOf, FILE_MAX, FILES_MAX, fileTypeOk, intakeScreen, megabytes, nameOk, pendingOf, reachOf,
} from "./intake";
import type { IntakeStatus } from "./types";

// A File of the given size without allocating it: only name, size and type are read
const file = (name: string, size = 1000, type = "") => {
  const f = new File([], name, { type });
  Object.defineProperty(f, "size", { value: size });
  return f;
};

describe("addFiles: what the upload takes", () => {
  it("takes PDF, JPG and PNG by extension, in any case and without a MIME type", () => {
    const got = addFiles([], [file("plan.PDF"), file("photo.jpeg"), file("wall.jpg"), file("scan.png")]);
    expect(got.files.map((f) => f.name)).toEqual(["plan.PDF", "photo.jpeg", "wall.jpg", "scan.png"]);
    expect(got.refused).toEqual([]);
  });

  it("refuses other types by name: DWG, DXF, HEIC, a document", () => {
    const got = addFiles([], [file("plan.dwg"), file("plan.dxf"), file("photo.heic"), file("notes.docx"), file("ok.pdf")]);
    expect(got.files.map((f) => f.name)).toEqual(["ok.pdf"]);
    expect(got.refused).toEqual([
      { name: "plan.dwg", reason: "type" }, { name: "plan.dxf", reason: "type" },
      { name: "photo.heic", reason: "type" }, { name: "notes.docx", reason: "type" },
    ]);
  });

  it("takes a file of exactly 100 MB and refuses a byte more", () => {
    const got = addFiles([], [file("a.pdf", FILE_MAX), file("b.pdf", FILE_MAX + 1)]);
    expect(got.files.map((f) => f.name)).toEqual(["a.pdf"]);
    expect(got.refused).toEqual([{ name: "b.pdf", reason: "size" }]);
  });

  it("stops at 20 files, counting those already in the list", () => {
    const had = Array.from({ length: FILES_MAX - 1 }, (_, i) => file(`p${i}.pdf`));
    const got = addFiles(had, [file("last.pdf"), file("extra.pdf")]);
    expect(got.files).toHaveLength(FILES_MAX);
    expect(got.refused).toEqual([{ name: "extra.pdf", reason: "count" }]);
  });

  it("takes the same file once", () => {
    const a = file("plan.pdf", 500);
    const got = addFiles([a], [file("plan.pdf", 500), file("plan.pdf", 501)]);
    expect(got.files).toHaveLength(2);
    expect(got.refused).toEqual([]);
  });

  it("checks the type by the name", () => {
    expect(fileTypeOk({ name: "x.Png" })).toBe(true);
    expect(fileTypeOk({ name: "pdf" })).toBe(false);
  });
});

describe("canSend: the Send button", () => {
  const files = [file("plan.pdf")];
  it("needs the consent, a file and a name for a new project", () => {
    expect(canSend({ name: "Квартира", files, consent: true, needName: true })).toBe(true);
    expect(canSend({ name: "Квартира", files, consent: false, needName: true })).toBe(false);
    expect(canSend({ name: "Квартира", files: [], consent: true, needName: true })).toBe(false);
    expect(canSend({ name: "   ", files, consent: true, needName: true })).toBe(false);
  });

  it("more files for a waiting project need no name", () => {
    expect(canSend({ name: "", files, consent: true, needName: false })).toBe(true);
    expect(canSend({ name: "", files, consent: false, needName: false })).toBe(false);
  });

  it("a name is 1–200 characters after trimming", () => {
    expect(nameOk(" a ")).toBe(true);
    expect(nameOk("x".repeat(200))).toBe(true);
    expect(nameOk("x".repeat(201))).toBe(false);
  });
});

describe("intakeScreen: what the page shows", () => {
  const base = { current: null, personal: true, operator: false, listed: true, count: 0, project: null };

  it("a «Мой ремонт» owner with no project gets the upload form, once the list has come", () => {
    expect(intakeScreen(base)).toBe("upload");
    expect(intakeScreen({ ...base, listed: false })).toBeNull();
    expect(intakeScreen({ ...base, count: 1 })).toBeNull();
  });

  it("a studio with no project keeps the welcome screen", () => {
    expect(intakeScreen({ ...base, personal: false })).toBeNull();
  });

  it("an open project: the waiting screen by status, the viewer when ready or with no status", () => {
    const open = (intake_status: IntakeStatus | null | undefined) =>
      intakeScreen({ ...base, current: "p1", count: 1, project: { intake_status } });
    expect(open("queued")).toBe("queued");
    expect(open("in_progress")).toBe("in_progress");
    expect(open("needs_input")).toBe("needs_input");
    expect(open("ready")).toBeNull();
    expect(open(null)).toBeNull();
    expect(open(undefined)).toBeNull();
  });

  it("an open project still loading: nothing over the viewer yet", () => {
    expect(intakeScreen({ ...base, current: "p1", project: null })).toBeNull();
  });

  it("the operator sees the viewer: a pushed project is checked before it is published", () => {
    expect(intakeScreen({ ...base, operator: true })).toBeNull();
    expect(intakeScreen({ ...base, operator: true, current: "p1", project: { intake_status: "in_progress" } })).toBeNull();
  });
});

describe("the rest", () => {
  it("pendingOf: only the statuses that hold the viewer back", () => {
    expect(pendingOf({ intake_status: "queued" })).toBe("queued");
    expect(pendingOf({ intake_status: "ready" })).toBeNull();
    expect(pendingOf({})).toBeNull();
    expect(pendingOf(null)).toBeNull();
  });

  it("failureOf: a refused upload in words when the server says nothing", () => {
    expect(failureOf(0)).toBe("network");
    expect(failureOf(413)).toBe("tooBig");
    expect(failureOf(409)).toBe("exists");
    expect(failureOf(415)).toBe("type");
    expect(failureOf(422)).toBe("type");
    expect(failureOf(403)).toBe("auth");
    expect(failureOf(500)).toBe("failed");
  });

  it("reachOf: e-mail first, Telegram after a phone login", () => {
    expect(reachOf({ email: "a@b.c", phone: "+380" })).toBe("email");
    expect(reachOf({ email: null, phone: "+380" })).toBe("telegram");
    expect(reachOf({})).toBe("none");
  });

  it("megabytes: one decimal, a small file is not 0", () => {
    expect(megabytes(0)).toBe(0);
    expect(megabytes(10)).toBe(0.1);
    expect(megabytes(12.34 * 1024 * 1024)).toBe(12.3);
  });
});

describe("autoOpenOf: the only project of «Мой ремонт» opens by itself", () => {
  const base = { current: null, studio: false, personal: true, operator: false, listed: true, list: [{ id: "p1" }], opened: false };

  it("an owner with one project and no #project goes into it", () => {
    expect(autoOpenOf(base)).toBe("p1");
  });

  it("not with 0 or 2+ projects, before the list, with a project or the studio settings open", () => {
    expect(autoOpenOf({ ...base, list: [] })).toBeNull();
    expect(autoOpenOf({ ...base, list: [{ id: "p1" }, { id: "p2" }] })).toBeNull();
    expect(autoOpenOf({ ...base, listed: false })).toBeNull();
    expect(autoOpenOf({ ...base, current: "p1" })).toBeNull();
    expect(autoOpenOf({ ...base, studio: true })).toBeNull();
  });

  it("not for studios and the operator, and once a session", () => {
    expect(autoOpenOf({ ...base, personal: false })).toBeNull();
    expect(autoOpenOf({ ...base, operator: true })).toBeNull();
    expect(autoOpenOf({ ...base, opened: true })).toBeNull();
  });
});
