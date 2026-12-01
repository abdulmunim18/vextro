import { useCallback, useRef, useState } from "react";

import ToastContext from "./toast-context";

const VISIBLE_MS = 4000;
const MAXIMUM_TOASTS = 3;

export default function ToastProvider({ children }) {
  const nextId = useRef(1);
  const [toasts, setToasts] = useState([]);

  const showToast = useCallback((message, { isError = false } = {}) => {
    const id = nextId.current;
    nextId.current += 1;
    setToasts((current) => [
      ...current.slice(1 - MAXIMUM_TOASTS),
      { id, message, isError },
    ]);
    window.setTimeout(
      () => setToasts((current) => current.filter((item) => item.id !== id)),
      VISIBLE_MS,
    );
  }, []);

  return (
    <ToastContext.Provider value={showToast}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 bottom-28 z-[90] grid justify-items-center gap-2 px-4"
        role="status"
      >
        {toasts.map((toast) => (
          <p
            className={`flex max-w-md items-center gap-3 rounded-lg px-4 py-3 text-sm font-medium text-white shadow-xl ${
              toast.isError ? "bg-red-700" : "bg-slate-900"
            }`}
            key={toast.id}
          >
            <span aria-hidden="true">{toast.isError ? "!" : "✓"}</span>
            {toast.message}
          </p>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
