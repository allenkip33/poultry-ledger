import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { ErrorBox } from "./ui.jsx";

// ---------------------------------------------------------------- toast

const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }) {
  const [msg, setMsg] = useState("");
  const timer = useRef();
  const toast = useCallback(m => {
    setMsg(m); clearTimeout(timer.current); timer.current = setTimeout(() => setMsg(""), 3200);
  }, []);
  return (
    <ToastCtx.Provider value={toast}>
      {children}
      <div className={`toast ${msg ? "show" : ""}`} role="status" aria-live="polite">{msg}</div>
    </ToastCtx.Provider>
  );
}

// ---------------------------------------------------------------- modal

/** Native <dialog>, so focus trapping and Esc come from the browser. */
export function Modal({ title, onClose, children }) {
  const ref = useRef();
  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) {
      if (typeof d.showModal === "function") d.showModal(); else d.setAttribute("open", "");
    }
    return () => { if (d?.open && typeof d.close === "function") d.close(); };
  }, []);
  return (
    <dialog ref={ref} onCancel={e => { e.preventDefault(); onClose(); }}>
      {title && <h2>{title}</h2>}
      {children}
    </dialog>
  );
}

/**
 * A modal form. onSubmit may throw; the message is shown in the dialog.
 * Closes (calling onDone) only when onSubmit succeeds.
 */
export function FormModal({ title, submitLabel = "Save", danger, onSubmit, onClose, onDone, children }) {
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={async e => {
        e.preventDefault(); setError(null); setBusy(true);
        try { await onSubmit(); onDone?.(); onClose(); } catch (err) { setError(err); } finally { setBusy(false); }
      }}>
        <ErrorBox error={error} />
        {children}
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
          <button type="button" className="btn" onClick={onClose}>Cancel</button>
          <button type="submit" className={`btn ${danger ? "danger" : "primary"}`} disabled={busy}>{submitLabel}</button>
        </div>
      </form>
    </Modal>
  );
}

// ---------------------------------------------------------------- ask()

const AskCtx = createContext(async () => null);
/** const ask = useAsk(); const reason = await ask({ title, message, input: true }) */
export const useAsk = () => useContext(AskCtx);

export function AskProvider({ children }) {
  const [req, setReq] = useState(null);
  const [value, setValue] = useState("");
  const [err, setErr] = useState("");
  const ask = useCallback(opts => new Promise(resolve => { setValue(""); setErr(""); setReq({ ...opts, resolve }); }), []);
  const done = v => { req.resolve(v); setReq(null); };
  return (
    <AskCtx.Provider value={ask}>
      {children}
      {req && (
        <Modal title={req.title} onClose={() => done(null)}>
          <form onSubmit={e => {
            e.preventDefault();
            if (req.input && value.trim().length < 3) { setErr("Give a reason of at least 3 characters."); return; }
            done(req.input ? value.trim() : true);
          }}>
            {req.message && <p>{req.message}</p>}
            {req.input && <input autoFocus placeholder={req.placeholder || "Reason"} value={value}
              onChange={e => setValue(e.target.value)} aria-label={req.placeholder || "Reason"} />}
            {err && <div className="err">{err}</div>}
            <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
              <button type="button" className="btn" onClick={() => done(null)}>Cancel</button>
              <button type="submit" className={`btn ${req.danger ? "danger" : "primary"}`} autoFocus={!req.input}>
                {req.confirm || "Confirm"}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </AskCtx.Provider>
  );
}
