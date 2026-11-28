// The client tour (decision 2026-11-22): only the client side (no right to review, the studio
// has it). It starts by itself once per browser, after the stage notice, once the project is
// loaded and "Overview" is open (the first visit opens it); "?" in the header replays it.
// "?tour" in the address starts it once for anyone, seen or not (widgets/Tour/seen.ts)

import { useCallback, useEffect, useState } from "react";
import { SPLASH_OUT_MS } from "@/shared/splash";
import { markTourSeen, tourForced, tourSeen, withoutTourParam } from "@/widgets/Tour/seen";

// client — the client side is open; idle — nothing else is on screen or loading
export function useTour(client: boolean, idle: boolean) {
  const [tour, setTour] = useState(false);  // the client tour is open (widgets/Tour)
  const [forced, setForced] = useState(() => tourForced(window.location.search));
  const tourReady = (client || forced) && idle;
  useEffect(() => {
    if (!tourReady || (!forced && tourSeen())) return;
    // The splash is still leaving over everything (shared/splash.ts): the tour comes after it
    const wait = setTimeout(() => {
      setTour(true);
      if (forced) {
        setForced(false);
        window.history.replaceState(window.history.state, "", withoutTourParam(window.location.href));
      }
    }, document.getElementById("splash") ? SPLASH_OUT_MS : 0);
    return () => clearTimeout(wait);
  }, [tourReady, forced]);
  const closeTour = useCallback(() => { markTourSeen(); setTour(false); }, []);
  return { tour, setTour, closeTour };
}
