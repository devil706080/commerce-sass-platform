import { useEffect, useEffectEvent } from "react";

// The inbox is a change signal only. Each page re-reads its own authorised data.
export function useOrderUpdates(refresh: () => void) {
  const update = useEffectEvent(refresh);
  useEffect(() => {
    const run = () => { if (!document.hidden) update(); };
    window.addEventListener("orders:changed", run);
    document.addEventListener("visibilitychange", run);
    const fallback = window.setInterval(run, 60000);
    return () => {
      window.removeEventListener("orders:changed", run);
      document.removeEventListener("visibilitychange", run);
      clearInterval(fallback);
    };
  }, []);
}
