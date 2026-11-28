// Photos and PDF reports of the task card (WorkCard)

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { deleteWorkPhoto, uploadWorkPhoto, WorkError } from "@/shared/api";
import { cx } from "@/shared/cx";
import { locale } from "@/shared/i18n";
import { IconButton } from "@/ui/IconButton";
import { Text } from "@/ui/Text";
import type { WorkState, WorkTask } from "@/shared/types";
import { canDeletePhoto, fileSize, isPdf, isPicture, PHOTO_MAX, type WorkRun } from "@/shared/work";
import css from "./WorkCard.module.scss";

// Photos and PDF reports: a grid of tiles, each opens the file in a new tab. Upload — several
// files one after another; a file over 15 MB is refused before sending; 413 / 415 of the server
// are said in words. On a phone (coarse pointer) there are two buttons: the camera and the gallery
// (capture alone would leave no way to pick an existing photo)
export function Photos({ task, state, run, busy, me, upload, onError }: {
  task: WorkTask; state: WorkState; run: WorkRun; busy: boolean; me: string | null; upload: boolean; onError: () => void;
}) {
  const { t } = useTranslation();
  const [sending, setSending] = useState<string | null>(null);   // the file being uploaded
  const [problems, setProblems] = useState<string[]>([]);
  const phone = typeof window !== "undefined" && !!window.matchMedia?.("(pointer: coarse)").matches;
  useEffect(() => setProblems([]), [task.id]);

  const send = async (files: FileList | null) => {
    if (!files?.length) return;
    const out: string[] = [];
    for (const file of Array.from(files)) {
      if (file.size > PHOTO_MAX) { out.push(t("work.card.tooBig", { name: file.name })); continue; }
      setSending(file.name);
      let refused: unknown = null;
      await run(async (key) => {
        try { return await uploadWorkPhoto(key, task.id, file); } catch (e) { refused = e; throw e; }
      });
      if (refused instanceof WorkError && refused.status === 413) out.push(t("work.card.tooBig", { name: file.name }));
      else if (refused instanceof WorkError && refused.status === 415) out.push(t("work.card.badType", { name: file.name }));
      else if (refused) out.push(t("work.card.uploadFailed", { name: file.name, error: (refused as Error).message }));
    }
    setSending(null);
    setProblems(out);
    if (out.length) onError();  // the reasons are under the photos, per file: not twice
  };
  const removePhoto = (id: string, name: string) => {
    if (confirm(t("work.card.deletePhotoAsk", { name }))) void run((key) => deleteWorkPhoto(key, id));
  };
  const picker = (capture: boolean, text: string) => (
    <label className={cx(css.upload, (busy || !!sending) && css.disabled)}>
      <input type="file" accept="image/*,application/pdf" multiple={!capture} capture={capture ? "environment" : undefined}
             disabled={busy || !!sending} onChange={(e) => { void send(e.target.files); e.target.value = ""; }} />
      {text}
    </label>
  );
  return (
    <div className={css.photos}>
      {task.photos.length > 0 ? (
        <ul className={css.grid}>
          {task.photos.map((p) => (
            <li key={p.id} className={css.photo}>
              <a href={p.url} target="_blank" rel="noreferrer" title={p.file_name}>
                {isPicture(p) ? <img src={p.url} alt={p.caption || p.file_name} loading="lazy" />
                  : <span className={css.file}>{isPdf(p) ? "PDF" : (p.file_name.split(".").pop() ?? "").toUpperCase()}</span>}
              </a>
              <span className={css.caption}>
                {p.caption || p.file_name}
                <span className="muted"> · {p.author} · {t("work.card.mb", { size: fileSize(p.size, locale()) })}</span>
              </span>
              {canDeletePhoto(p, task, state.plan, state.can, me) && (
                <IconButton variant="round" size="sm" className={css.unphoto} disabled={busy} label={t("work.card.deletePhoto")}
                            onClick={() => removePhoto(p.id, p.file_name)}>×</IconButton>
              )}
            </li>
          ))}
        </ul>
      ) : <Text size="small" tone="muted">{t("work.card.noPhotos")}</Text>}
      {upload && (
        <div className={css.row}>
          {phone ? (
            <>
              {picker(true, t("work.card.shoot"))}
              {picker(false, t("work.card.pick"))}
            </>
          ) : picker(false, t("work.card.upload"))}
        </div>
      )}
      {sending && <Text size="small" tone="muted" role="status">{t("work.card.uploading", { name: sending })}</Text>}
      {problems.length > 0 && <ul className={css.problems} role="alert">{problems.map((x) => <li key={x}>{x}</li>)}</ul>}
    </div>
  );
}
