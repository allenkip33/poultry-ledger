import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { get, onSync, session, syncState } from "./api.js";

/** The signed-in user; re-renders on sign-in, sign-out or an expired session. */
export function useSession() {
  return useSyncExternalStore(
    fn => { window.addEventListener("pl:session", fn); return () => window.removeEventListener("pl:session", fn); },
    () => localStorage.getItem("pl.user"),
  ) ? session.user : null;
}

export function useSyncStatus() {
  return useSyncExternalStore(onSync, syncState);
}

/**
 * GET a URL (with the offline copy from api.js). Pass null to skip.
 * Returns { data, error, loading, reload }.
 */
export function useApi(url) {
  // Data is tagged with the URL it came from, so a screen never renders one
  // URL's data with another's shape (e.g. switching report tabs). A reload of
  // the same URL keeps the old data on screen until the new copy arrives.
  const [state, setState] = useState({ url: null, data: null, error: null, loading: false });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!url) return;
    let live = true;
    setState(s => ({ ...s, loading: true, error: null }));
    get(url).then(data => live && setState({ url, data, error: null, loading: false }))
      .catch(error => live && setState({ url, data: null, error, loading: false }));
    return () => { live = false; };
  }, [url, tick]);
  const reload = useCallback(() => setTick(t => t + 1), []);
  const mine = url && state.url === url;
  return { data: mine ? state.data : null, error: mine ? state.error : null,
    loading: url ? !mine || state.loading : false, reload };
}

/** Call fn after the value has stopped changing for ms. */
export function useDebounced(value, ms = 350) {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

/** Re-run loaders whenever any screen signals that the books changed. */
export function useLedgerChanged(fn) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    const h = () => ref.current();
    window.addEventListener("pl:changed", h);
    return () => window.removeEventListener("pl:changed", h);
  }, []);
}

export const ledgerChanged = () => window.dispatchEvent(new Event("pl:changed"));

/** Read ?a=b from the hash route. */
export { useSearchParams } from "react-router-dom";
