import { useWorkspacePreferences } from "../context/useWorkspacePreferences";
import { MARKETPLACE_FILTERS } from "../utils/smeDashboard";
import SMEIcon from "./SMEIcon";

// Wide screens show these in the top bar and others in the page header.
export default function SMEMarketplaceFilters({ className }) {
  const { platforms, togglePlatform } = useWorkspacePreferences();

  return (
    <div
      aria-label="Marketplace filter"
      className={`sme-card h-12 items-center gap-1 px-2 ${className}`}
      role="group"
    >
      {MARKETPLACE_FILTERS.map(({ code, label }) => {
        const isActive = platforms.includes(code);

        return (
          <button
            aria-pressed={isActive}
            className="flex min-h-9 items-center gap-2 rounded-md px-3 text-sm font-semibold hover:bg-(--sme-soft)"
            data-tone={isActive ? "purple" : undefined}
            key={code}
            onClick={() => togglePlatform(code)}
            title={
              isActive
                ? `Stop filtering by ${label}`
                : `Show only ${label} data. With no marketplace selected, all are shown.`
            }
            type="button"
          >
            {code === "daraz" ? (
              <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24">
                <path d="M12 1 21 6v12l-9 5-9-5V6l9-5Z" fill="#f57224" />
                <path d="M9 8v8l7-4-7-4Z" fill="#ffffff" />
              </svg>
            ) : (
              <span
                aria-hidden="true"
                className="grid size-5 place-items-center rounded-full bg-[#1677d2] text-xs font-bold text-white"
              >
                P
              </span>
            )}
            {label}
            {isActive ? <SMEIcon className="size-3.5" name="check" /> : null}
          </button>
        );
      })}
    </div>
  );
}
