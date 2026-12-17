// A multipart upload with progress: fetch does not report how much of the body is sent, so large
// files ("Мой ремонт" design projects, up to 100 MB each) go through XMLHttpRequest. A refusal
// carries the HTTP status and the server's detail; the user's cancel is UploadAborted.

export class UploadError extends Error {
  // status 0: no answer (network); detail is the server text, "" if there is none
  constructor(readonly status: number, readonly detail: string) { super(detail || `HTTP ${status}`); }
}

export class UploadAborted extends Error {
  constructor() { super("aborted"); }
}

export interface UploadOptions {
  onProgress?: (part: number) => void;  // 0…1 of the body sent
  signal?: AbortSignal;
}

// The detail of an error answer: a string, or "" (a 422 list or not JSON)
export function detailOf(text: string): string {
  try {
    const d: unknown = (JSON.parse(text) as { detail?: unknown }).detail;
    return typeof d === "string" ? d : "";
  } catch {
    return "";
  }
}

export function upload<T>(url: string, form: FormData, { onProgress, signal }: UploadOptions = {},
                          make: () => XMLHttpRequest = () => new XMLHttpRequest()): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    if (signal?.aborted) { reject(new UploadAborted()); return; }
    const xhr = make();
    const stop = () => xhr.abort();
    signal?.addEventListener("abort", stop, { once: true });
    const done = () => signal?.removeEventListener("abort", stop);
    xhr.open("POST", url);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable && e.total > 0) onProgress?.(Math.min(1, e.loaded / e.total)); };
    xhr.onload = () => {
      done();
      if (xhr.status >= 200 && xhr.status < 300) {
        try { resolve(JSON.parse(xhr.responseText) as T); } catch { reject(new UploadError(xhr.status, "")); }
      } else {
        reject(new UploadError(xhr.status, detailOf(xhr.responseText)));
      }
    };
    xhr.onerror = () => { done(); reject(new UploadError(0, "")); };
    xhr.onabort = () => { done(); reject(new UploadAborted()); };
    xhr.send(form);
  });
}
