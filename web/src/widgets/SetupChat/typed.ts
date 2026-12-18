// The assistant "types" before it speaks (decision 2026-12-18): three dots for a while, then the
// whole message. The while is random, a little longer for a longer message. With reduced motion
// the message is there at once.

import { useEffect, useRef, useState } from "react";
import { REDUCED_MOTION } from "@/shared/consts";

const MIN = 450, PER_CHAR = 5, MAX = 1600;  // ms: the base of the wait by the length of the message
const SPREAD = 0.35;                        // …and how far a wait strays from it, either way

// instant: no dots, the message at once — reduced motion; the tests of the screens around the
// chat set it so as not to wait
export const pace = { instant: REDUCED_MOTION };

export const typingMs = (length: number, random = Math.random()): number =>
  Math.round(Math.min(MAX, MIN + length * PER_CHAR) * (1 - SPREAD + 2 * SPREAD * random));

// [said, finish]: said — the dots are over, the message is shown; finish ends the wait now (a click
// on the dots). hold: the wait has not started (an earlier message is still being typed).
// onDone — once, when the message is shown
export function useTyping(length: number, onDone?: () => void, hold = false): [boolean, () => void] {
  const [said, setSaid] = useState(pace.instant);
  const [ms] = useState(() => typingMs(length));
  const done = useRef(onDone);
  const told = useRef(false);
  useEffect(() => { done.current = onDone; });
  useEffect(() => {
    if (hold) return;
    if (said) {
      if (!told.current) { told.current = true; done.current?.(); }
      return;
    }
    const id = setTimeout(() => setSaid(true), ms);
    return () => clearTimeout(id);
  }, [said, hold, ms]);
  return [said, () => setSaid(true)];
}
