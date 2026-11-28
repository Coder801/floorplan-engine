// Notes for stories and tests (no API), in the shapes of docs/service-api.md («Просмотр: заметки на
// листах»): one note of each side and state — open from the client, the studio's checking, an
// applied one of the installer, a resolved one, one whose element is gone — and the list as the
// studio sees it.

import type { Note, NoteList } from "@/shared/notes";
import { note, noteMessage } from "@/shared/testData";

export const NOTES: Note[] = [
  note({ id: "n1", number: 1, waiting_for_you: true }),
  note({
    id: "n2", number: 2, audience: "studio", state: "checking", waiting_for: null,
    anchor: { key: "wall:kitchen.w1", sheet: "plan", at: { plan: [1500, 120] }, present: true },
    messages: [noteMessage({ id: "m2", author_label: "Олег", role: "designer", text: "Добавить розетку у окна, 300 от пола", accepted: true })],
    accepted_message_id: "m2",
  }),
  note({
    id: "n3", number: 3, audience: "installer", state: "applied", waiting_for: null,
    anchor: { key: "point:p1", sheet: "elevations", at: { wall: "kitchen.w1", x: 400, y: 300, plan: [400, 120] }, present: true },
    messages_count: 2, mine: false,
    messages: [
      noteMessage({ id: "m3", author_label: "Сергей", role: "installer", text: "Розетку выше — до 900, мешает столешница", mine: false, accepted: true }),
      noteMessage({ id: "m4", author: "analyzer", author_label: "", role: "", text: "", mine: false,
                    meta: { verdict: "satisfied", reason: "высота дана числом", changes: ["electrical.yaml: points.p1.height 300 → 900"] } }),
    ],
  }),
  note({ id: "n4", number: 4, state: "resolved", closed_at: "2026-11-28T12:00:00Z", waiting_for: null }),
  note({ id: "n5", number: 5, anchor: { key: "point:deleted", sheet: "electrical", at: { plan: [200, 300] }, present: false }, waiting_for: "studio" }),
];

export const noteList = (notes: Note[] = NOTES): NoteList => ({ notes, waiting_for_you: notes.filter((n) => n.waiting_for_you).length });
