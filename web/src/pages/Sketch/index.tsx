// The first visit of a client (decision 2026-12-17): instead of the project page — a preliminary
// sketch of the electrics and, beside it (under it on a narrow screen), a chat with the questions of the setup wizard. No prices,
// works, sheets or cable routes until the answers are in: then the project is built and the viewer
// opens. The same screen asks anew after "Reset settings" (widgets/ResetSetup), then with a way back
// to the project (onLeave). Who sees it and when — pages/Viewer/useSketch.ts.

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { Drawing } from "@/engine/sheet/drawing";
import type { WizardBody } from "@/shared/api";
import type { ThreadsApi } from "@/shared/threads";
import type { Page, Project } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Heading } from "@/ui/Heading";
import { Logo } from "@/ui/Logo";
import { MarkLoader } from "@/ui/MarkLoader";
import { Tag } from "@/ui/Tag";
import { SetupChat } from "@/widgets/SetupChat";
import { SketchPlan } from "@/widgets/SketchPlan";
import type { Setup } from "@/widgets/Wizard/steps";
import css from "./Sketch.module.scss";

interface Props {
  project: Project;
  setup: Setup | null;      // null while the project is still loading
  page: Page | null;        // the electrical sheet; null while it is loading
  drawing: Drawing | null;
  settings?: ReactNode;     // the gear: theme, language, sign out
  onProjects?: () => void;  // back to the list, with more than one project
  onBuild: (body: WizardBody) => Promise<void>;
  onAsIs: () => void;
  onLeave?: () => void;     // after a reset: to the project without answering
  api?: Pick<ThreadsApi, "general">;
  preview?: boolean;        // "?sketch": the studio looks at it, nothing is saved
}

export function Sketch({ project, setup, page, drawing, settings, onProjects, onBuild, onAsIs, onLeave, api, preview }: Props) {
  const { t } = useTranslation();
  const loader = <div className={css.loader} role="status"><MarkLoader /></div>;
  return (
    <div className={css.sketch}>
      <header className={css.head}>
        <Logo />
        <div className={css.name}>
          <Heading level={1} size="subheading" className={css.title}>{project.title}</Heading>
          <Tag variant="outline">{t(preview ? "sketch.preview" : "sketch.tag")}</Tag>
        </div>
        <div className={css.tools}>
          {onLeave && <Button onClick={onLeave}>{t("sketch.leave")}</Button>}
          {onProjects && <Button onClick={onProjects}>{t("sketch.projects")}</Button>}
          {settings}
        </div>
      </header>
      {page && drawing ? <SketchPlan page={page} drawing={drawing} /> : loader}
      {setup ? <SetupChat key={project.id} project={project} setup={setup} onBuild={onBuild} onAsIs={onAsIs} api={api} preview={preview} /> : <div />}
    </div>
  );
}
