// The studio's band under the header when accepted notes wait for the redraw (docs/notes-mode.md,
// decision 5): «Правок ждут перерисовки: 3» and «Перерисовать чертёж». The button sends
// POST /notes/redraw (202 — the build runs on the server, the answer is its status with the model
// version being built); while it runs, RebuildModal covers the page, as on a variant change, and
// GET /notes/redraw is asked every POLL_MS until the redraw of that version is over (shared/notes.ts,
// redrawState): built — the page reads the sheets again (onDone); insufficient or failed — the
// band shows the server's error. A refusal (409: the AI is still editing, a redraw is already
// running, nothing to redraw) — its text in the band.

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { notesApi, redrawState, type NotesApi } from "@/shared/notes";
import { POLL_MS } from "@/shared/threadList";
import { Button } from "@/ui/Button";
import { Text } from "@/ui/Text";
import { RebuildModal } from "@/widgets/RebuildModal";
import css from "./RedrawBanner.module.scss";

interface Props {
  projectKey: string;
  applied: number;              // Project.notes_applied
  onDone: () => void;           // built: read the project and its sheets again
  onFailed?: () => void;        // not built: read the notes and the project again
  api?: NotesApi;
  pollMs?: number;
}

export function RedrawBanner({ projectKey, applied, onDone, onFailed, api = notesApi, pollMs = POLL_MS }: Props) {
  const { t } = useTranslation();
  // The redraw being waited for: the model version the POST answered with
  const [running, setRunning] = useState<{ version: number | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const hooks = useRef({ onDone, onFailed });
  hooks.current = { onDone, onFailed };

  useEffect(() => {
    if (!running) return;
    let alive = true, asking = false;  // one read at a time; the first answer that ends it ends it
    const timer = setInterval(() => {
      if (asking) return;
      asking = true;
      api.redrawStatus(projectKey).then((s) => {
        asking = false;
        if (!alive) return;
        const state = redrawState(s, running.version);
        if (state === "waiting") return;
        alive = false;
        setRunning(null);
        if (state === "done") hooks.current.onDone();
        else { setError(s.error || t("notes.redrawFailed")); hooks.current.onFailed?.(); }
      }, () => { asking = false; /* no network: ask again on the next tick */ });
    }, pollMs);
    return () => { alive = false; clearInterval(timer); };
  }, [running, api, projectKey, pollMs, t]);

  if (applied <= 0 && !running) return null;
  const start = async () => {
    setError(null);
    try {
      const s = await api.redraw(projectKey);
      setRunning({ version: s.version });
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <div className={css.band} role="status">
      {running && <RebuildModal title={t("notes.redrawing")} note={t("notes.redrawingNote")} />}
      <span>{t("notes.pending", { n: applied })}</span>
      <Button size="sm" variant="primary" disabled={!!running} onClick={() => void start()}>{t("notes.redraw")}</Button>
      {error && <Text as="span" size="small" tone="critical" role="alert">{error}</Text>}
    </div>
  );
}
