// The project was rebuilt while the tab is open (build in a terminal, an edit in another tab):
// the sheets in page memory are stale. The build time (built, out/report.json) is checked every
// EVERY_MS and when the tab becomes visible again; if it changed, onRebuilt (reload the sheets).
// While a queued rebuild is waited for (watchBuilding below), this slow check is off.

const EVERY_MS = 10_000;

// built is the build time the sheets were opened with; load fetches the latest build time from the API
export function watchRebuild(load: () => Promise<number | null>, built: number | null,
                             onRebuilt: () => void, every = EVERY_MS): () => void {
  let done = false;
  const check = async () => {
    if (done || document.hidden) return;
    let now: number | null;
    try { now = await load(); } catch { return; }  // no network is not a reason to reload
    if (!done && now !== null && now !== built) { done = true; onRebuilt(); }
  };
  const timer = setInterval(check, every);
  document.addEventListener("visibilitychange", check);
  window.addEventListener("focus", check);
  return () => {
    done = true;
    clearInterval(timer);
    document.removeEventListener("visibilitychange", check);
    window.removeEventListener("focus", check);
  };
}

// A rebuild queued by the server (an answer or the wizard saved, the build runs in the background:
// docs/service-api.md, `queued`; or the project opened with `building`): the project card is read
// every BUILDING_MS, one read at a time, until the build is over. Over means building false and a
// new build time (onDone(true): read the sheets again); building false with the same time twice in a
// row means the build ended without a new build, for example it failed (onDone(false)). A
// network error is only a missed read. Several edits in a row are one wait: the server builds the
// latest model version, building stays true until it is built.

export const BUILDING_MS = 2_500;
// How often the viewer asks while it waits; component tests make it short
export const buildingPoll = { every: BUILDING_MS };

export interface BuildState { built: number | null; building?: boolean }

export function watchBuilding<P extends BuildState>(load: () => Promise<P>, built: number | null,
                                                    onDone: (rebuilt: boolean, now: P) => void,
                                                    every = BUILDING_MS): () => void {
  let done = false, asking = false, idle = 0;
  const check = async () => {
    if (done || asking || document.hidden) return;
    asking = true;
    let now: P;
    try { now = await load(); } catch { return; } finally { asking = false; }
    if (done) return;
    if (now.building) { idle = 0; return; }
    const rebuilt = now.built !== null && now.built !== built;
    if (!rebuilt && ++idle < 2) return;
    done = true;
    onDone(rebuilt, now);
  };
  const timer = setInterval(check, every);
  document.addEventListener("visibilitychange", check);
  return () => {
    done = true;
    clearInterval(timer);
    document.removeEventListener("visibilitychange", check);
  };
}
