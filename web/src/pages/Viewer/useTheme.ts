// Theme: system → light → dark; canvas and 3D are recoloured

import { useEffect, useState } from "react";
import type { Theme } from "@/shared/consts";
import { applyTheme, savedTheme } from "@/shared/palette";
import { view } from "@/shared/store";

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(savedTheme);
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
