// "Мой ремонт" upload (docs/my-renovation-launch.md, steps 2 and 4б): the project name (no address),
// the files — picked or dropped, PDF, JPG, PNG, checked here against the limits (shared/intake.ts),
// a list with sizes and "remove" — a hint to strip personal data first, what we can parse, and the
// consent with a link to the policy. "Send" is on with the box ticked, a name and a file; the upload
// shows its progress and can be cancelled, a refusal shows the server's detail.
// With onGuest set — an upload without an account (pages/Upload): an e-mail for the letters too, and the
// answer is the access code instead of a card.
// With project set — more files for a project that waits for them (needs_input): files only.

import { useId, useRef, useState, type DragEvent, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { addSources, createGuestProject, createProject, type GuestUpload } from "@/shared/api";
import { cx } from "@/shared/cx";
import { locale } from "@/shared/i18n";
import { ACCEPT, addFiles, canSend, emailOk, failureOf, FILE_MAX, FILES_MAX, GUEST_TOTAL_MAX, megabytes, NAME_MAX, totalOk } from "@/shared/intake";
import type { ProjectSummary } from "@/shared/types";
import { UploadAborted, UploadError, type UploadOptions } from "@/shared/upload";
import { Button } from "@/ui/Button";
import { Checkbox } from "@/ui/Checkbox";
import { Heading } from "@/ui/Heading";
import { IconButton } from "@/ui/IconButton";
import { ProgressBar } from "@/ui/ProgressBar";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import { TextField } from "@/ui/TextField";
import css from "./IntakeUpload.module.scss";

export type IntakeSend = (body: { name: string; files: File[] }, opts: UploadOptions) => Promise<ProjectSummary>;

interface Props {
  project?: string | null;     // the key of a project waiting for files (needs_input): files only
  onDone?: (card: ProjectSummary) => void;
  onGuest?: (made: GuestUpload) => void;  // without an account
  send?: IntakeSend;           // Storybook and tests: without the API
  initial?: { name?: string; files?: File[]; consent?: boolean };  // Storybook: a filled form
}

const LIMIT_MB = FILE_MAX / 1024 / 1024;

export function IntakeUpload({ project = null, onDone, onGuest, send, initial }: Props) {
  const { t } = useTranslation();
  const [name, setName] = useState(initial?.name ?? "");
  const [email, setEmail] = useState("");
  const [files, setFiles] = useState<File[]>(initial?.files ?? []);
  const [refused, setRefused] = useState<string[]>([]);
  const [consent, setConsent] = useState(initial?.consent ?? false);
  const [progress, setProgress] = useState<number | null>(null);  // null: not sending
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);  // files are dragged over the drop zone
  const picker = useRef<HTMLInputElement>(null);
  const abort = useRef<AbortController | null>(null);
  const filesId = useId();
  const sending = progress !== null;
  const ok = canSend({ name, files, consent, needName: !project }) && (!onGuest || emailOk(email));

  const add = (picked: File[]) => {
    if (!picked.length) return;
    const got = addFiles(files, picked);
    setFiles(got.files);
    setRefused(got.refused.map((r) => t(`intake.refused.${r.reason}`, { name: r.name, mb: LIMIT_MB, n: FILES_MAX })));
    setError(null);
  };
  const remove = (i: number) => { setFiles(files.filter((_, j) => j !== i)); setRefused([]); };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (!sending) add([...e.dataTransfer.files]);
  };
  const onDrag = (e: DragEvent) => {
    e.preventDefault();
    if (!sending) setOver(true);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!ok || sending) return;
    if (onGuest && !totalOk(files)) {  // refused here: the server would cut the connection halfway
      setError(t("intake.errors.total", { mb: GUEST_TOTAL_MAX / 1024 / 1024 }));
      return;
    }
    const ctl = new AbortController();
    abort.current = ctl;
    setError(null);
    setProgress(0);
    const opts: UploadOptions = { onProgress: setProgress, signal: ctl.signal };
    const run: IntakeSend = send ?? ((body, opts) => (project ? addSources(project, body.files, opts) : createProject(body.name, body.files, opts)));
    try {
      if (onGuest) {
        const made = await createGuestProject(name, email, files, opts);
        setProgress(null);
        onGuest(made);
        return;
      }
      const card = await run({ name: name.trim(), files }, opts);
      setProgress(null);
      onDone?.(card);
    } catch (err) {
      setProgress(null);
      if (err instanceof UploadAborted) return;
      setError(err instanceof UploadError
        ? err.detail || t(`intake.errors.${failureOf(err.status)}`, { mb: LIMIT_MB, n: FILES_MAX })
        : t("intake.errors.failed"));
    } finally {
      abort.current = null;
    }
  };

  return (
    <form className={css.upload} onSubmit={(e) => void submit(e)} noValidate>
      <fieldset className={css.fields} disabled={sending}>
        {!project && (
          <TextField label={t("intake.name")} hint={t("intake.nameHint")} value={name} maxLength={NAME_MAX}
                     autoComplete="off" required onChange={(e) => setName(e.target.value)} />
        )}
        {onGuest && (
          <TextField label={t("intake.email")} hint={t("intake.emailHint")} type="email" value={email} maxLength={320}
                     autoComplete="email" required onChange={(e) => setEmail(e.target.value)} />
        )}
        <Stack as="section" gap={2} aria-labelledby={filesId}>
          <Heading level={2} size="subheading" id={filesId}>{t("intake.files")}</Heading>
          <Text size="small" className={css.privacy}>{t("intake.privacy")}</Text>
          <div className={cx(css.drop, over && css.over)} onDragEnter={onDrag} onDragOver={onDrag}
               onDragLeave={() => setOver(false)} onDrop={onDrop}>
            <Text tone="muted">{t("intake.drop")}</Text>
            <Button onClick={() => picker.current?.click()}>{t("intake.pick")}</Button>
            <Text size="small" tone="muted">{t("intake.limits", { mb: LIMIT_MB, n: FILES_MAX })}</Text>
            <input ref={picker} type="file" multiple accept={ACCEPT} hidden aria-label={t("intake.pick")}
                   onChange={(e) => { add([...(e.target.files ?? [])]); e.target.value = ""; }} />
          </div>
          <Text size="small" tone="muted">{t("intake.formats")}</Text>
          {files.length > 0 && (
            <>
              <Text size="small" tone="muted">{t("intake.count", { n: files.length, max: FILES_MAX })}</Text>
              <ul className={css.list}>
                {files.map((f, i) => (
                  <li key={`${f.name}/${f.size}`} className={css.file}>
                    <Text as="span" className={css.fileName}>{f.name}</Text>
                    <Text as="span" size="small" tone="muted" mono>
                      {t("intake.mb", { size: megabytes(f.size).toLocaleString(locale()) })}
                    </Text>
                    <IconButton variant="close" size="sm" label={t("intake.remove", { name: f.name })} onClick={() => remove(i)} />
                  </li>
                ))}
              </ul>
            </>
          )}
          {refused.map((r) => <Text key={r} size="small" tone="critical" role="alert">{r}</Text>)}
        </Stack>
        <Stack gap={1}>
          <Checkbox checked={consent} onChange={setConsent} label={<Text as="span" size="small">{t("intake.consent")}</Text>} />
          <a className={css.policy} href="/privacy" target="_blank" rel="noopener">{t("intake.policy")}</a>
        </Stack>
      </fieldset>
      {sending ? (
        <Stack gap={2} aria-live="polite">
          <ProgressBar value={progress >= 1 ? null : progress} label={t("intake.progress")} />
          <Stack direction="row" align="center" justify="between" gap={3}>
            <Text size="small" tone="muted">
              {progress >= 1 ? t("intake.saving") : t("intake.sending", { percent: Math.round(progress * 100) })}
            </Text>
            <Button onClick={() => abort.current?.abort()}>{t("intake.cancel")}</Button>
          </Stack>
        </Stack>
      ) : (
        <Button type="submit" variant="primary" size="lg" block disabled={!ok}>
          {project ? t("intake.sendMore") : t("intake.send")}
        </Button>
      )}
      {error && <Text tone="critical" role="alert">{error}</Text>}
    </form>
  );
}
