// The header panel over the side panel (questions, sources, project, notes): which one is open and
// whether it is sliding away

import { useCallback, useState } from "react";
import type { DrawerTab } from "@/shared/consts";
import { view } from "@/shared/store";

export function useDrawer() {
  const [drawer, setDrawer] = useState<DrawerTab | null>(null);  // questions, sources, project
  const [closing, setClosing] = useState(false);                // the panel slides away
  // The same button closes (the panel slides away), another one opens its panel
  const toggleDrawer = (tab: DrawerTab) => {
    if (drawer === tab && !closing) setClosing(true);
    else { setDrawer(tab); setClosing(false); }
  };
  const closeDrawer = useCallback(() => setClosing(true), []);
  const drawerClosed = useCallback(() => {
    setDrawer(null); setClosing(false);
    if (view.get().noteOpen) view.set({ noteOpen: null });  // no card, no lit pin
  }, []);
  return { drawer, setDrawer, closing, setClosing, toggleDrawer, closeDrawer, drawerClosed };
}
