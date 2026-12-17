// The client's question threads and general threads for the dialog: read on open and when the project is read again;
// while a thread is checked or the chat assistant answers in it the list is asked again every
// POLL_MS, and a thread that left checking
// (resolved — a new model version and a build) makes the page read the project again (onSettled).
// GET /threads answering 404 — no threads on this server: onUnavailable, the panel goes back to
// answers.yaml. reload answers with the list it read (null — it failed).

import { useCallback, useEffect, useRef, useState } from "react";
import { isMoving, mergeGeneral, POLL_MS } from "@/shared/threadList";
import { ThreadError, type ThreadList, type ThreadsApi } from "@/shared/threads";
import type { Project } from "@/shared/types";

export interface FeedList {
  list: ThreadList | null;
  error: string | null;
  reload: () => Promise<ThreadList | null>;
}

export function useFeedList(api: ThreadsApi, project: Project, onUnavailable: () => void, onSettled: () => void): FeedList {
  const [list, setList] = useState<ThreadList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const checking = useRef<Set<string>>(new Set());
  const hooks = useRef({ onUnavailable, onSettled });
  hooks.current = { onUnavailable, onSettled };
  const key = project.id;

  const reload = useCallback(async () => {
    try {
      // The messages to the studio without a question (kind general) are in the dialog too; an older
      // server without them answers 422 — the questions alone
      const [questions, general] = await Promise.all([api.list(key), api.list(key, "general").catch(() => null)]);
      const found = mergeGeneral(questions, general);
      const now = new Set(found.threads.filter((x) => x.state === "checking").map((x) => x.id));
      const ended = [...checking.current].some((id) => !now.has(id));
      checking.current = now;
      setList(found);
      setError(null);
      if (ended) hooks.current.onSettled();
      return found;
    } catch (e) {
      if (e instanceof ThreadError && e.status === 404) hooks.current.onUnavailable();
      else setError((e as Error).message);
      return null;
    }
  }, [api, key]);

  useEffect(() => { void reload(); }, [reload, project]);

  const waits = list?.threads.some(isMoving) ?? false;
  useEffect(() => {
    if (!waits) return;
    const timer = setTimeout(() => void reload(), POLL_MS);
    return () => clearTimeout(timer);
  }, [waits, list, reload]);

  return { list, error, reload };
}
