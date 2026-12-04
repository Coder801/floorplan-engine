// Theme: system → light → dark (and the admin themes for a superuser, consts.ADMIN_THEMES); canvas
// and 3D are recoloured. A saved admin theme without the right falls back to "Auto"

import { useEffect, useState } from "react";
import { themesFor, type Theme } from "@/shared/consts";
import { applyTheme, savedTheme } from "@/shared/palette";
import { view } from "@/shared/store";

export function useTheme(admin = false) {
  const [saved, setTheme] = useState<Theme>(savedTheme);
  const theme: Theme = themesFor(admin).includes(saved) ? saved : "system";
  useEffect(() => {
    applyTheme(theme);
    view.set({ themeTick: view.get().themeTick + 1 });
  }, [theme]);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const bump = () => view.set({ themeTick: view.get().themeTick + 1 });
    mq.addEventListener("change", bump);
    return () => mq.removeEventListener("change", bump);
  }, []);
  return [theme, setTheme] as const;
}
