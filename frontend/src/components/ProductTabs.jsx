import { useState } from "react";

// Panels stay mounted after their first visit, so they load only once and
// keep what the shopper did in them. `tabs` is [[key, label, content], ...].
export default function ProductTabs({ tabs, active, onChange }) {
  const [visited, setVisited] = useState([active]);

  if (!visited.includes(active)) setVisited([...visited, active]);

  function handleKeyDown(event) {
    const index = tabs.findIndex(([key]) => key === active);
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;

    event.preventDefault();
    const [next] = tabs[(index + step + tabs.length) % tabs.length];
    onChange(next);
    document.getElementById(`product-tab-${next}`)?.focus();
  }

  return (
    <div className="mt-5 scroll-mt-28" id="product-tabs">
      <div
        aria-label="Product information"
        className="sme-card flex gap-1 overflow-x-auto p-1.5"
        onKeyDown={handleKeyDown}
        role="tablist"
      >
        {tabs.map(([key, label]) => (
          <button
            aria-controls={`product-panel-${key}`}
            aria-selected={key === active}
            className={`min-h-10 shrink-0 rounded-md px-5 text-sm transition ${
              key === active
                ? "bg-(--sme-accent) font-semibold text-white"
                : "text-(--sme-muted) hover:bg-(--sme-soft) hover:text-(--sme-ink)"
            }`}
            id={`product-tab-${key}`}
            key={key}
            onClick={() => onChange(key)}
            role="tab"
            tabIndex={key === active ? 0 : -1}
            type="button"
          >
            {label}
          </button>
        ))}
      </div>

      {tabs.map(([key, , content]) =>
        visited.includes(key) ? (
          <div
            aria-labelledby={`product-tab-${key}`}
            className="sme-panels mt-5"
            hidden={key !== active}
            id={`product-panel-${key}`}
            key={key}
            role="tabpanel"
          >
            {content}
          </div>
        ) : null,
      )}
    </div>
  );
}
