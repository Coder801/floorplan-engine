// What the viewer writes about the open project: answers to questions, the studio review of an
// answer, threads settled by the AI check, the setup wizard and its reset. A write that rebuilt the project
// re-reads the sheets (rebuilt), any other one only the project.

import { useState } from "react";
import { getProject, resetSetup, reviewAnswer, saveAnswer, saveWizard, type ReviewOutcome, type WizardBody } from "@/shared/api";
import type { Answer } from "@/shared/questions";
import type { Project } from "@/shared/types";

type Writes = {
  setProject: (p: Project) => void;
  rebuilt: () => void;       // the project was rebuilt: the sheets are read again
  closeWizard: () => void;
};

export function useAnswers(current: string | null, { setProject, rebuilt, closeWizard }: Writes) {
  const [answering, setAnswering] = useState(false);  // an answer from a question card is being saved
  const [choosing, setChoosing] = useState(false);  // the variant is being saved and the project rebuilt

  // Saves an answer while the card shows it is busy, then reads what changed
  const saved = async <R extends { rebuilt: boolean }>(project: string, save: () => Promise<R>): Promise<R> => {
    setAnswering(true);
    try {
      const result = await save();
      if (result.rebuilt) rebuilt();
      else setProject(await getProject(project));
      return result;
    } finally {
      setAnswering(false);
    }
  };

  // An answer from the question card: no modal, the panel stays usable during the rebuild.
  // A text answer changes no sheet, so only the project is read again
  const answerQuestion = (id: string, answer: Answer | null) =>
    current ? saved(current, () => saveAnswer(current, id, answer)) : Promise.resolve(null);

  // The studio reviews a client answer: taken into account rebuilds, sent back only saves
  const reviewQuestion = (id: string, outcome: ReviewOutcome, comment?: string) =>
    current ? saved(current, () => reviewAnswer(current, id, outcome, comment)) : Promise.resolve(null);

  // Threads (the database viewer): the AI check of an accepted answer ended — the questions and the
  // answers are read again; a new model version is built by the server, shared/rebuild.ts sees it
  const settleThreads = async () => {
    if (!current) return;
    try { setProject(await getProject(current)); } catch { /* the next rebuild check reads it */ }
  };

  // The setup wizard: all choices at once, one rebuild; a refusal stays in the wizard
  const applyWizard = async (body: WizardBody) => {
    if (!current) return false;
    setChoosing(true);
    try {
      const result = await saveWizard(current, body);
      if (result.rebuilt) rebuilt();
      else setProject(await getProject(current));
      closeWizard();
      return true;
    } finally {
      setChoosing(false);
    }
  };

  // The setup starts over, one rebuild; false — there was nothing to reset
  const startOver = async () => {
    if (!current) return false;
    setChoosing(true);
    try {
      const result = await resetSetup(current);
      if (result.rebuilt) rebuilt();
      return result.rebuilt;
    } finally {
      setChoosing(false);
    }
  };

  return { answering, choosing, answerQuestion, reviewQuestion, settleThreads, applyWizard, startOver };
}
