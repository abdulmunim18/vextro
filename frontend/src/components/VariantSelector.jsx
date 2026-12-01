import { optionsForDimension } from "../utils/variantOffers";

export default function VariantSelector({ model, choices, onSelect }) {
  return (
    <div className="mt-6 space-y-5">
      {model.dimensions.map(([key, label], index) => (
        <fieldset key={key}>
          <legend className="mb-2 text-sm font-bold text-vextro-ink">{label}</legend>
          <div className="flex flex-wrap gap-2">
            {optionsForDimension(model, index, choices).map((option) => {
              const active = option.isActive;
              const isAll = option.value === null;
              return (
                <button key={isAll ? "all" : `value-${option.value}`} type="button" aria-pressed={active}
                  disabled={!option.choices}
                  onClick={() => onSelect(option.choices)}
                  className={`flex min-h-11 min-w-16 flex-col items-center justify-center gap-1 rounded-xl border px-3 py-2 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-vextro-primary disabled:cursor-not-allowed ${active ? "border-vextro-primary bg-(--sme-accent-soft) ring-1 ring-vextro-primary" : "border-vextro-border bg-(--sme-card) enabled:hover:border-vextro-primary"} ${option.choices ? "text-vextro-ink" : "!bg-(--sme-soft) text-slate-500"}`}>
                  {key === "color" && isAll && (
                    <span aria-hidden="true" className="my-1 size-8 rounded-full"
                      style={{ background: "conic-gradient(#ef4444, #f59e0b, #22c55e, #0ea5e9, #8b5cf6, #ec4899, #ef4444)" }} />
                  )}
                  {key === "color" && option.image && (
                    <img src={option.image} alt="" loading="lazy" referrerPolicy="no-referrer"
                      onError={(event) => { event.currentTarget.hidden = true; }}
                      className={`h-10 w-12 object-contain ${option.choices ? "" : "grayscale"}`} />
                  )}
                  {option.label}
                  {isAll && key === "color" && (
                    <span className="text-[10px] font-medium">
                      {option.count} {option.count === 1 ? "listing" : "listings"}
                    </span>
                  )}
                  {!isAll && option.choices && option.soldOut && (
                    <span className="text-[10px] font-medium">
                      {option.listed ? "Sold out" : "Not listed"}
                    </span>
                  )}
                  {!option.choices && <span className="text-[10px] font-medium">Unavailable</span>}
                </button>
              );
            })}
          </div>
        </fieldset>
      ))}
    </div>
  );
}
