// Interface strings, Russian for now (uk and en later, like web/src/shared/i18n). Words for codes
// from the API: roles, states, account and studio kinds, audit actions.
import type { Section } from "./route";

export const SECTION: Record<Section, string> = {
  summary: "Сводка", intake: "Очередь", studios: "Студии", users: "Люди", clients: "Клиенты", projects: "Проекты", feedback: "Отзывы", events: "Журнал",
};

export const ROLE: Record<string, string> = {
  owner: "владелец", designer: "проектировщик", installer: "монтажник",
  client: "хозяин квартиры", support: "поддержка",
  viewer: "просмотр", client_code: "заказчик",
};
export const STUDIO_ROLES = ["owner", "designer", "installer"];
export const PROJECT_ROLES = ["client", "installer"];
// Access code kinds (access_codes.issue_code): a view code, a client code (answers and the wizard)
export const CODE_ROLES = ["viewer", "client_code"];

// Services of a project, in catalogue order (decision 2026-11-23): the viewer hides the sections of
// those switched off. A service that is not built yet is marked "soon" and changes nothing so far
export const SERVICES: { key: string; label: string; soon?: boolean }[] = [
  { key: "electrical", label: "Электрика" },
  { key: "plumbing", label: "Сантехника" },
  { key: "demolition", label: "Монтаж/демонтаж", soon: true },
  // A function, not a drawing section (decision 2026-12-21): the "Tasks" tab with the purchase
  { key: "work", label: "Задачи и закупка" },
];

export const STATE: Record<string, string> = {
  active: "действует", accepted: "принято", revoked: "отозван", expired: "истёк",
};

export const ACCOUNT: Record<string, string> = { client: "хозяин квартиры", pro: "студия" };
export const KIND: Record<string, string> = {
  studio: "фирма", personal: "Мой ремонт", unowned: "без владельца",
};
// How a client comes to a project (ClientRow.kind)
export const CLIENT_KIND: Record<string, string> = {
  personal: "Мой ремонт", studio: "Клиент студии", none: "Без проекта",
};
export const CLIENT_KINDS = ["personal", "studio", "none"];
export const BUSINESS: Record<string, string> = {
  design: "дизайн и проект", electric: "электромонтаж", construction: "ремонт", master: "частный мастер",
};

export const ACTION: Record<string, string> = {
  login: "вход", project_create: "проект создан", project_adopt: "проект передан владельцу",
  firm_register: "фирма зарегистрирована", invite: "приглашение", invite_accept: "приглашение принято",
  code_issue: "код выдан", code_revoke: "код отозван", code_login: "вход по коду",
  support_grant: "доступ поддержки", support_revoke: "доступ поддержки снят", support_access: "поддержка открыла",
  admin_block: "заблокирован", admin_unblock: "разблокирован", admin_logout: "сеансы завершены",
  admin_member_add: "добавлен участник", admin_member_role: "роль изменена",
  admin_member_remove: "участник убран", admin_invite_revoke: "приглашение отозвано",
  admin_project_services: "сервисы проекта изменены",
  admin_project_assistant: "ассистент проекта изменён", admin_studio_assistant: "лимит ассистента студии изменён",
  member_term: "срок доступа",
  upload_consent: "согласие при загрузке", intake_files: "догрузка файлов", intake_pull: "оператор взял проект",
  intake_publish: "статус разбора (CLI)", intake_status: "статус разбора", admin_intake: "статус разбора",
  admin_studio_plan: "тариф изменён", admin_sources_delete: "исходники удалены",
};

// Plan of a space (docs/free-plan.md)
export const PLAN: Record<string, string> = { free: "бесплатный", pro: "платный" };
export const PLANS = ["free", "pro"];

// Status of a "Мой ремонт" project in the queue (docs/my-renovation-launch.md)
export const INTAKE: Record<string, string> = {
  queued: "в очереди", in_progress: "разбирается", needs_input: "нужны данные", ready: "готов",
};

// An event in the log: the action word, with the detail its payload carries (the new term)
export function eventLabel(action: string, payload: Record<string, unknown>): string {
  if (action === "admin_studio_plan" && typeof payload.to === "string") {
    return `Тариф: ${word(PLAN, typeof payload.from === "string" ? payload.from : null)} → ${word(PLAN, payload.to)}`;
  }
  if ((action === "admin_intake" || action === "intake_status" || action === "intake_publish") && typeof payload.to === "string") {
    return `Разбор: ${word(INTAKE, payload.to)}`;
  }
  if (action === "member_term") {
    const days = payload.access_days;
    return `Срок доступа: ${typeof days === "number" ? `${days} дн.` : "бессрочно"}`;
  }
  return word(ACTION, action);
}

export const word = (dict: Record<string, string>, key: string | null | undefined) =>
  key == null ? "—" : dict[key] ?? key;

// Product feedback: kinds and statuses
export const FEEDBACK_KIND: Record<string, string> = { bug: "ошибка", idea: "идея", other: "другое" };
export const FEEDBACK_STATUS: Record<string, string> = { new: "новый", seen: "просмотрен", done: "сделано" };
