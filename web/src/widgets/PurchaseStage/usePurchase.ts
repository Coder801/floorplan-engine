// The purchase state of the "Tasks" tab (its "Purchase" view): loaded when the view opens; every
// write is followed by a fresh GET — to buy, packs and the status of a row depend on the catalog
// and on what was bought, so the page does not patch rows itself. One write at a time.

import { useCallback, useEffect, useRef, useState } from "react";
import { getPurchase } from "@/shared/api";
import type { PurchaseRun } from "@/shared/purchase";
import type { PurchaseState } from "@/shared/types";

export interface PurchaseControl {
  state: PurchaseState | null;
  error: string | null;   // the last refusal or load failure, server text
  busy: boolean;
  run: PurchaseRun;
  clearError: () => void;
}

export function usePurchase(key: string | null, active: boolean): PurchaseControl {
  const [state, setState] = useState<PurchaseState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const current = useRef(key);
  current.current = key;

  useEffect(() => { setState(null); setError(null); }, [key]);

  // Each opening reads the list again: the plan, the catalog or the client may have changed it
  useEffect(() => {
    if (!key || !active) return;
    let alive = true;
    getPurchase(key).then((s) => { if (alive) { setState(s); setError(null); } },
                          (e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [key, active]);

  const run = useCallback<PurchaseRun>(async (call) => {
    const k = current.current;
    if (!k) return false;
    setBusy(true);
    try {
      await call(k);
      const next = await getPurchase(k);
      if (current.current === k) { setState(next); setError(null); }
      return true;
    } catch (e) {
      if (current.current === k) setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }, []);

  const clearError = useCallback(() => setError(null), []);
  return { state, error, busy, run, clearError };
}
