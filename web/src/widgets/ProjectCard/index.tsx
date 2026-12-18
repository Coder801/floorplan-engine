// Project card: plan preview, stages, build time, on the start screen (Welcome) and in the
// project menu (ProjectsMenu). The image is the plan preview from the model (out/preview.svg,
// written by build); while it loads, the loading mark in the same frame; without it (not built, or
// it failed to load), an empty frame.

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { base, getText } from "@/shared/api";
import { cx } from "@/shared/cx";
import { label, locale } from "@/shared/i18n";
import { pendingOf } from "@/shared/intake";
import type { ProjectSummary } from "@/shared/types";
import { Card } from "@/ui/Card";
import { MarkLoader } from "@/ui/MarkLoader";
import { Tag } from "@/ui/Tag";
import { Text } from "@/ui/Text";
import css from "./ProjectCard.module.scss";

// The core writes the SVG (thumbnail.py): only paths and lines with classes, colours come from ProjectCard.module.scss.
// Kept for the session by address (the build time is in it): the project menu mounts its cards
// on every opening, and a card it has shown once does not ask the server again
const previews = new Map<string, Promise<string>>();
function loadPreview(url: string): Promise<string> {
  let got = previews.get(url);
  if (!got) {
    got = getText(url);
    previews.set(url, got);
    got.catch(() => previews.delete(url));  // a failed one is asked again next time
  }
  return got;
}
const ready = new Map<string, string>();  // loaded ones: drawn on the first render, no loading mark

function Preview({ p }: { p: ProjectSummary }) {
  const url = p.preview ? `${base(p.id)}/out/preview.svg?t=${p.built ?? 0}` : null;
  // undefined — still loading, null — none or failed: an empty frame
  const [svg, setSvg] = useState<string | null | undefined>(() => (url ? ready.get(url) : null));
  useEffect(() => {
    if (!url) { setSvg(null); return; }
    const known = ready.get(url);
    if (known !== undefined) { setSvg(known); return; }
    let alive = true;
    setSvg(undefined);
    loadPreview(url).then((t) => { ready.set(url, t); if (alive) setSvg(t); }, () => alive && setSvg(null));
    return () => { alive = false; };
  }, [url]);
  if (svg === undefined) return <div className={cx(css.plan, css.loading)} aria-hidden="true"><MarkLoader size={32} /></div>;
  if (svg === null) return <div className={css.plan} aria-hidden="true" />;
  return <div className={cx(css.plan, css.real)} aria-hidden="true" dangerouslySetInnerHTML={{ __html: svg }} />;
}

const date = (t: number | null) =>
  (t ? new Date(t * 1000).toLocaleDateString(locale(), { day: "numeric", month: "long", year: "numeric" }) : null);

export function ProjectCard({ p, onOpen, current = false }: {
  p: ProjectSummary;
  onOpen: (key: string) => void;
  current?: boolean;
}) {
  const { t } = useTranslation();
  const built = date(p.built);
  const pending = pendingOf(p);
  return (
    <Card as="button" type="button" variant="panel" padding="none" interactive selected={current} className={css.card}
          aria-current={current || undefined} onClick={() => onOpen(p.id)}>
      <Preview p={p} />
      <div className={css.body}>
        <Text as="div" weight="bold" className={css.title}>{p.title}</Text>
        <Text as="div" size="small" tone="muted" mono>{p.name}</Text>
        <div className={css.stages}>
          {p.stages.filter((s) => s.status !== "absent").map((s) => (
            <Tag key={s.stage} variant="outline" tone="inherit" className={`st-${s.status}`} title={label("status", s.status)}>
              {label("stage", s.stage)}
            </Tag>
          ))}
        </div>
        <div className={cx(css.meta, "small")}>
          {/* "Мой ремонт" before the operator publishes it: where it is in the queue, not the build */}
          {pending ? <span className={pending === "needs_input" ? "sev-major" : "muted"}>{t(`intake.status.${pending}`)}</span>
            : <span className="muted">{built ? t("welcome.built", { date: built }) : t("welcome.notBuilt")}</span>}
          {p.open_questions > 0 && <span className="sev-major">{t("welcome.questions", { n: p.open_questions })}</span>}
          {p.stale && <span className="sev-critical">{t("welcome.stale")}</span>}
        </div>
      </div>
    </Card>
  );
}
