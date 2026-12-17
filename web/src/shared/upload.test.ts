import { describe, expect, it, vi } from "vitest";
import { detailOf, upload, UploadAborted, UploadError } from "./upload";

// A stand-in for XMLHttpRequest: the test plays the server by calling the handlers
class FakeXhr {
  status = 0;
  responseText = "";
  method = "";
  url = "";
  body: FormData | null = null;
  aborted = false;
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;
  upload: { onprogress: ((e: { loaded: number; total: number; lengthComputable: boolean }) => void) | null } = { onprogress: null };
  open(method: string, url: string) { this.method = method; this.url = url; }
  send(body: FormData) { this.body = body; }
  abort() { this.aborted = true; this.onabort?.(); }
  answer(status: number, body: unknown) { this.status = status; this.responseText = JSON.stringify(body); this.onload?.(); }
}

const start = (opts = {}) => {
  const xhr = new FakeXhr();
  const form = new FormData();
  form.append("name", "Квартира");
  const done = upload<{ id: string }>("/api/projects", form, opts, () => xhr as unknown as XMLHttpRequest);
  return { xhr, done, form };
};

describe("upload", () => {
  it("posts the form and gives the answer; progress goes 0…1", async () => {
    const onProgress = vi.fn();
    const { xhr, done, form } = start({ onProgress });
    expect(xhr.method).toBe("POST");
    expect(xhr.url).toBe("/api/projects");
    expect(xhr.body).toBe(form);
    xhr.upload.onprogress?.({ loaded: 25, total: 100, lengthComputable: true });
    xhr.upload.onprogress?.({ loaded: 5, total: 0, lengthComputable: false });  // unknown: skipped
    xhr.upload.onprogress?.({ loaded: 100, total: 100, lengthComputable: true });
    xhr.answer(201, { id: "p1" });
    await expect(done).resolves.toEqual({ id: "p1" });
    expect(onProgress.mock.calls).toEqual([[0.25], [1]]);
  });

  it("a refusal carries the status and the server's detail", async () => {
    const { xhr, done } = start();
    xhr.answer(413, { detail: "plan.pdf: больше 100 МБ" });
    const err = await done.catch((e: unknown) => e);
    expect(err).toBeInstanceOf(UploadError);
    expect(err).toMatchObject({ status: 413, detail: "plan.pdf: больше 100 МБ" });
  });

  it("no answer is status 0", async () => {
    const { xhr, done } = start();
    xhr.onerror?.();
    await expect(done).rejects.toMatchObject({ status: 0, detail: "" });
  });

  it("the signal cancels the request", async () => {
    const ctl = new AbortController();
    const { xhr, done } = start({ signal: ctl.signal });
    ctl.abort();
    await expect(done).rejects.toBeInstanceOf(UploadAborted);
    expect(xhr.aborted).toBe(true);
  });

  it("an already cancelled signal sends nothing", async () => {
    const ctl = new AbortController();
    ctl.abort();
    const { xhr, done } = start({ signal: ctl.signal });
    await expect(done).rejects.toBeInstanceOf(UploadAborted);
    expect(xhr.body).toBeNull();
  });

  it("detailOf: a string detail, or nothing", () => {
    expect(detailOf('{"detail":"нет"}')).toBe("нет");
    expect(detailOf('{"detail":[{"loc":["body"]}]}')).toBe("");
    expect(detailOf("<html>")).toBe("");
  });
});
