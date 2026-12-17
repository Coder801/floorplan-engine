// The tab of the login screen this browser opens first: the one opened last. Whoever has logged in
// (or got a code for an upload) has a project, so the next time it is the project tab
import { remember, remembered } from "@/shared/palette";

export type LoginTab = "new" | "project";
export const TAB_KEY = "gate:tab";
export const lastTab = (): LoginTab => (remembered(TAB_KEY) === "project" ? "project" : "new");
export const rememberTab = (tab: LoginTab) => remember(TAB_KEY, tab);
