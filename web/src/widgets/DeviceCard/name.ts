// Full name of a panel device for the card: name from the build (no abbreviations, with the
// poles), otherwise a fallback by kind from the dictionary (device.kinds; an old .epd has no
// name), otherwise none. The abbreviations in the tables stay: the card spells them out.

import i18n, { anyKey } from "@/shared/i18n";
import type { PanelDevice } from "@/shared/types";

export function deviceName(dev: Pick<PanelDevice, "kind" | "name">): string | null {
  if (dev.name?.trim()) return dev.name;
  const key = `device.kinds.${dev.kind}`;
  return i18n.exists(key) ? anyKey(i18n.t)(key) : null;
}
