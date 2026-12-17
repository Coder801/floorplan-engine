// Questions as threads (the database viewer, docs/question-threads.md, "Просмотр"): the studio
// sees tabs by audience — client, installer, studio — with the live count and a dot where
// something waits for it; the client and the installer see only their own list (the server
// filters it). Above — how many wait for this person (waiting_for_you of the server). A row:
// severity, stage, the chain ("3-й тред по вопросу"), the state and "waiting for you" or whose
// turn it is (waiting_for); one row opens at a time into its card
// (widgets/ThreadCard). Finished threads fold away as in the folder viewer. While a thread is
// checked and its card is closed, the list asks again every POLL_MS; a thread that left checking
// (resolved — a new model version and a build) makes the page read the project again (onSettled).
// GET /threads answering 404 — no threads on this server: onUnavailable, the panel goes back to
// answers.yaml. General threads (kind general: a message to the studio without a question, GET
// ?kind=general) are rows too, named «Сообщение от <author>», on the tab of the author's side; their
// card is the note's (accept — the AI edits, applied, close). For the studio the strip also says what
// the chat assistant has spent this month out of its limit, or that it does not answer now.

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { cx } from "@/shared/cx";
import i18n, { label } from "@/shared/i18n";
import type { QuestionsMemory } from "@/shared/questions";
import { audienceOf, firstTab, isLive, isMoving, lastWords, mergeGeneral, POLL_MS, tabCounts, threadOrder } from "@/shared/threadList";
import { ThreadError, threadsApi, type AssistantSpend, type Thread, type ThreadList, type ThreadsApi } from "@/shared/threads";
import type { Audience, Project } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Tabs } from "@/ui/Tabs";
import { Tag } from "@/ui/Tag";
import { Text } from "@/ui/Text";
import { ThreadCard } from "@/widgets/ThreadCard";
import css from "./Threads.module.scss";

interface Props {
  project: Project;
  extraFor: (qid: string) => ReactNode;                // the form and links of the questions panel
  notice?: ReactNode;                                  // the rebuild band of a form answer
  drafts: Record<string, string>;                      // replies under "thread:<id>"
  onDraft: (key: string, text: string) => void;
  memory: React.MutableRefObject<QuestionsMemory>;     // the open thread and tab outlive the panel
  onUnavailable: () => void;
  onSettled: () => void;
  api?: ThreadsApi;
  ids?: boolean;                                       // question ids (q1…) for the studio: the engineering interface only
}

const SEVERITY: Record<string, string | undefined> = { critical: css.critical, major: css.major, minor: css.minor };
const draftKey = (id: string) => `thread:${id}`;

export function Threads({ project: p, extraFor, notice, drafts, onDraft, memory, onUnavailable, onSettled, api = threadsApi, ids = true }: Props) {
  const { t } = useTranslation();
  const studio = p.can?.review === true;
  const [found, setFound] = useState<ThreadList | null>(null);
  const threads = found?.threads ?? null;
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Audience | null>((memory.current.tab as Audience | undefined) ?? null);
  const [openId, setOpenId] = useState<string | null>(memory.current.thread ?? null);
  const [closedShown, setClosedShown] = useState(false);
  memory.current.thread = openId;
  if (tab) memory.current.tab = tab;
  const checking = useRef<Set<string>>(new Set());  // what was checking at the last read
  const hooks = useRef({ onUnavailable, onSettled });
  hooks.current = { onUnavailable, onSettled };

  const load = useCallback(async () => {
    try {
      // The messages to the studio without a question (kind general) join the list; an older
      // server without them answers 422 — the list is the questions alone
      const [questions, general] = await Promise.all([api.list(p.id), api.list(p.id, "general").catch(() => null)]);
      const list = mergeGeneral(questions, general);
      const now = new Set(list.threads.filter((x) => x.state === "checking").map((x) => x.id));
      const ended = [...checking.current].some((id) => !now.has(id));
      checking.current = now;
      setFound(list);
      setError(null);
      if (ended) hooks.current.onSettled();
    } catch (e) {
      if (e instanceof ThreadError && e.status === 404) hooks.current.onUnavailable();
      else setError((e as Error).message);
    }
  }, [api, p.id]);

  // Read again when the project is read again (an answer by a form, a rebuild)
  useEffect(() => { void load(); }, [load, p]);

  // A thread is checked (or answered by the chat assistant) with its card closed: only the list tells when it ends
  const unseen = threads?.some((x) => isMoving(x) && x.id !== openId) ?? false;
  useEffect(() => {
    if (!unseen) return;
    const timer = setTimeout(() => void load(), POLL_MS);
    return () => clearTimeout(timer);
  }, [unseen, threads, load]);

  if (error && !threads) {
    return (
      <div className={css.failed} role="alert">
        <Text tone="critical">{t("threads.failed", { message: error })}</Text>
        <Button onClick={() => void load()}>{t("threads.retry")}</Button>
      </div>
    );
  }
  if (!found || !threads) return <Text tone="muted">{t("threads.loading")}</Text>;

  const counts = tabCounts(threads);
  const shownTab = tab ?? firstTab(counts);
  const shown = threadOrder(studio ? threads.filter((x) => audienceOf(x) === shownTab) : threads);
  const waiting = found.waiting_for_you;
  const live = shown.filter((x) => isLive(x.state));
  // "Waiting for you" tells rows apart: only when the list holds both kinds
  const marked = live.some((x) => x.waiting_for_you) && live.some((x) => !x.waiting_for_you);
  const done = shown.filter((x) => !isLive(x.state));

  const open = (id: string) => {
    const found = threads.find((x) => x.id === id);
    if (found && studio) setTab(audienceOf(found));
    setOpenId(id);
  };

  const row = (x: Thread) => {
    return (
      <Row key={x.id} thread={x} ids={studio && ids} marked={marked} open={openId === x.id} onToggle={() => setOpenId(openId === x.id ? null : x.id)}>
        <ThreadCard projectKey={p.id} summary={x} can={p.can} extra={x.question ? extraFor(x.question.id) : null} api={api}
                    draft={drafts[draftKey(x.id)] ?? ""} onDraft={(text) => onDraft(draftKey(x.id), text)}
                    onChanged={() => void load()} onOpen={open} />
      </Row>
    );
  };

  const list = (
    <>
      {!shown.length && <Text tone="muted" className={css.empty}>{t(threads.length ? "threads.emptyTab" : "threads.empty")}</Text>}
      {live.length > 0 && <><div className={css.group}>{t("threads.groupLive")}</div>{live.map(row)}</>}
      {done.length > 0 && (() => {
        const unfolded = closedShown || done.some((x) => x.id === openId);
        return (
          <>
            <button type="button" className={cx(css.group, css.fold)} aria-expanded={unfolded} onClick={() => setClosedShown(!unfolded)}>
              <span>{`${t("threads.groupClosed")} · ${done.length}`}</span>
              <span className={css.chevron} aria-hidden="true">{unfolded ? "▴" : "▾"}</span>
            </button>
            {unfolded && done.map(row)}
          </>
        );
      })()}
    </>
  );

  return (
    <>
      <div className={css.strip}>
        <div className={css.counts}>
          {waiting
            ? <span><b>{waiting}</b> {t(studio ? "threads.waitingDecision" : "threads.waitingMine")}</span>
            : <span>{t("threads.waitingNone")}</span>}
        </div>
        {studio && found.assistant && <div className={css.readOnly}>{spendLine(found.assistant, t, i18n.language)}</div>}
        {!p.can?.answer && !studio && <div className={css.readOnly}>{t("threads.readOnly")}</div>}
        {notice}
        {error && <Text size="small" tone="critical" role="alert">{error}</Text>}
      </div>
      {studio ? (
        <Tabs label={t("threads.tabs")} value={shownTab} onChange={setTab}
              tabs={counts.map((c) => ({
                value: c.audience, label: t(`threads.audience.${c.audience}`), count: c.live || undefined, mark: c.waiting > 0,
                ariaLabel: c.waiting ? t("threads.tabWaiting", { name: t(`threads.audience.${c.audience}`), n: c.waiting }) : undefined,
              }))}>
          {list}
        </Tabs>
      ) : list}
    </>
  );
}

// «Ассистент за месяц: 0,25 $ из 1,00 $», or why it does not answer the client now
function spendLine(a: AssistantSpend, t: TFunction, locale: string): string {
  if (!a.on) return t("threads.assistantOff");
  const sum = (value: number) => new Intl.NumberFormat(locale, { style: "currency", currency: "USD", currencyDisplay: "narrowSymbol" }).format(value);
  const spent = t("threads.assistantSpent", { spent: sum(a.month_usd), limit: sum(a.limit_usd ?? a.default_usd) });
  return a.over ? `${spent}. ${t(a.over === "studio" ? "threads.assistantOverStudio" : "threads.assistantOver")}` : spent;
}

interface RowProps { thread: Thread; ids: boolean; marked: boolean; open: boolean; onToggle: () => void; children: ReactNode }

// A general thread has no question: it is named by its author
function generalTitle(x: Thread): string {
  const who = x.messages.find((m) => m.author === "user")?.author_label;
  return who ? i18n.t("threads.generalFrom", { who }) : i18n.t("threads.general");
}

function Row({ thread: x, ids, marked, open, onToggle, children }: RowProps) {
  const { t } = useTranslation();
  const q = x.question;
  const mine = x.waiting_for_you;
  const turn = x.waiting_for;
  const last = lastWords(x);
  return (
    <div className={cx(css.row, SEVERITY[q?.severity ?? ""], !isLive(x.state) && css.done, open && css.expanded)}>
      <button type="button" className={css.head} aria-expanded={open} onClick={onToggle}>
        <span className={css.meta}>
          <span className={q?.severity ? `sev-${q.severity}` : undefined}>
            {[q?.severity && label("severity", q.severity), q?.stage && label("stage", q.stage)].filter(Boolean).join(" · ")}
            {x.chain > 1 && ` · ${t("threads.chain", { n: x.chain })}`}
            {ids && q && <span className={cx(css.id, "mono muted")}>{` · ${q.id}`}</span>}
          </span>
          <span className={css.marks}>
            {x.state !== "open" && <span className={cx(css.word, css[x.state])}>{t(`threads.state.${x.state}`)}</span>}
            {mine && marked && <Tag tone="accent">{t("threads.waitingYou")}</Tag>}
            {!mine && turn && x.state === "open" && (
              <span className={cx(css.word, "muted")}>{t(turn === "studio" ? "threads.waitingStudio" : "threads.waitingAddressee")}</span>
            )}
          </span>
        </span>
        <span className={css.chevron} aria-hidden="true">{open ? "▴" : "▾"}</span>
        <span className={cx(css.text, !open && css.clamp)}>{q?.text ?? (x.kind === "general" ? generalTitle(x) : "")}</span>
        {!open && last && <span className={cx(css.summary, css.clamp, "muted")}>{last.text}</span>}
      </button>
      {open && children}
    </div>
  );
}
