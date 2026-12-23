// The client's chat (widgets/ChatButton): who has the button, how many threads wait for the client
// and whether the button floats. The count is read with the project; while the chat is open its own
// list gives it (onWaiting), so the number falls as the client answers. assistant — the chat
// assistant answers in the client's chat (ThreadList.assistant.on of the general list): the pinned
// hint gets "Ask the assistant" (widgets/Tip).

import { useEffect, useState } from "react";
import { PHONE_PX } from "@/shared/consts";
import { mergeGeneral } from "@/shared/threadList";
import { threadsApi } from "@/shared/threads";
import type { Project } from "@/shared/types";

const isPhone = () => window.innerWidth <= PHONE_PX;

// readOnly — an older revision is open: nothing is written into it
export function useChat(project: Project | null, readOnly: boolean) {
  // An older server has no side: the questions stay a tab
  const chat = project?.side === "client" && project.work === true && !readOnly;
  const [waiting, setWaiting] = useState(0);
  const [assistant, setAssistant] = useState(false);
  const [phone, setPhone] = useState(isPhone);
  useEffect(() => {
    const onResize = () => setPhone(isPhone());
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  const id = chat ? project.id : null;
  useEffect(() => { setWaiting(0); setAssistant(false); }, [id]);
  useEffect(() => {
    if (!id) return;
    let alive = true;
    Promise.all([threadsApi.list(id), threadsApi.list(id, "general").catch(() => null)]).then(
      ([questions, general]) => {
        if (!alive) return;
        setWaiting(mergeGeneral(questions, general).waiting_for_you);
        setAssistant(general?.assistant?.on === true);
      },
      () => undefined,  // no count: the chat itself shows the error
    );
    return () => { alive = false; };
  }, [id, project]);
  return { chat, waiting, setWaiting, phone, assistant: chat && assistant };
}
