// The input of a chat (ClientFeed, a note's thread in ThreadCard): a text field of one line that
// grows with the text up to a few lines (Grow: Enter sends, Shift+Enter — a new line) and the
// send button with an arrow (SendButton). The form around them is the caller's: ClientFeed puts a
// number field in place of Grow for a value question.

import { useEffect, useRef } from "react";
import { TextArea } from "@/ui/TextArea";
import { IconButton } from "@/ui/IconButton";
import css from "./ChatInput.module.scss";

export const MAX = 2000;  // characters of a message

export function Grow({ label, value, disabled = false, onChange, onEnter }: {
  label: string; value: string; disabled?: boolean; onChange: (v: string) => void; onEnter: () => void;
}) {
  const ref = useRef<HTMLTextAreaElement | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [value]);
  return (
    <TextArea ref={ref} className={css.grow} rows={1} maxLength={MAX} aria-label={label} placeholder={label} value={value} disabled={disabled}
              onChange={(ev) => onChange(ev.target.value)}
              onKeyDown={(ev) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); onEnter(); } }} />
  );
}

// A submit button: the form's onSubmit sends
export function SendButton({ label, disabled }: { label: string; disabled: boolean }) {
  return (
    <IconButton type="submit" variant="framed" size="lg" label={label} className={css.send} disabled={disabled}>
      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
        <path d="M9 15V3M4 8l5-5 5 5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="square" />
      </svg>
    </IconButton>
  );
}
