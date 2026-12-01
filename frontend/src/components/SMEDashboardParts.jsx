import { useEffect, useId, useRef, useState } from "react";

import { useWorkspacePreferences } from "../context/useWorkspacePreferences";
import {
  DATE_PRESETS,
  SCORE_LABELS,
  buildRange,
  formatNumber,
  formatRange,
  getRangeError,
  getToday,
} from "../utils/smeDashboard";
import SMEIcon from "./SMEIcon";
import SMEMarketplaceFilters from "./SMEMarketplaceFilters";

const SCORE_COLORS = {
  good: "var(--sme-green)",
  below_average: "var(--sme-orange)",
  poor: "var(--sme-red)",
};

// Use `alignEnd` near the right edge, so the text stays on the screen.
export function SMEInfo({ text, alignEnd = false }) {
  const tooltipId = useId();

  return (
    <span className="group relative inline-flex">
      <button
        aria-describedby={tooltipId}
        aria-label="More information"
        className="text-(--sme-muted)"
        type="button"
      >
        <SMEIcon className="size-4" name="info" />
      </button>
      <span
        className={`pointer-events-none absolute top-full z-40 mt-2 hidden w-60 rounded-lg border border-(--sme-line) bg-(--sme-card) p-3 text-xs font-normal leading-5 text-(--sme-ink) shadow-lg group-focus-within:block group-hover:block ${
          alignEnd ? "right-0" : "left-1/2 -translate-x-1/2"
        }`}
        id={tooltipId}
        role="tooltip"
      >
        {text}
      </span>
    </span>
  );
}

export function SMECard({
  title,
  subtitle,
  info,
  action,
  children,
  className = "",
  id,
}) {
  return (
    <section
      className={`sme-card flex min-w-0 scroll-mt-28 flex-col p-4 ${className}`}
      id={id}
    >
      <header className="mb-3 flex min-h-8 flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 className="text-[15px] font-bold">
            {title}
            {subtitle ? (
              <span className="ml-1 text-xs font-normal text-(--sme-muted)">
                {subtitle}
              </span>
            ) : null}
          </h2>
          {info ? <SMEInfo text={info} /> : null}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

// Shows the loading, error and empty states a card shares. It renders its
// children only when there is something to show.
export function SMEContent({ request, isEmpty, empty, children }) {
  if (request.error) {
    return (
      <div className="grid flex-1 place-items-center p-6 text-center" role="alert">
        <div>
          <p className="text-sm text-(--sme-red)">{request.error}</p>
          <button
            className="sme-outline-button mt-3 min-h-9 px-4 text-xs"
            onClick={request.reload}
            type="button"
          >
            Try again
          </button>
        </div>
      </div>
    );
  }

  if (!request.data) {
    return (
      <div
        aria-label="Loading"
        className="min-h-32 flex-1 animate-pulse rounded-lg bg-(--sme-soft)"
        role="status"
      />
    );
  }

  if (isEmpty) {
    return (
      <div className="grid min-h-32 flex-1 place-items-center p-4 text-center text-sm leading-6 text-(--sme-muted)">
        <div>{empty}</div>
      </div>
    );
  }

  return (
    <div
      aria-busy={request.isLoading}
      className={`flex min-w-0 flex-1 flex-col transition-opacity ${
        request.isLoading ? "opacity-60" : ""
      }`}
    >
      {children}
    </div>
  );
}

export function SMEChange({
  value,
  label,
  suffix = "%",
  goodWhenDown = false,
}) {
  if (value === null || value === undefined) return null;

  const number = Number(value);
  const isGood = goodWhenDown ? number < 0 : number > 0;
  const color =
    number === 0
      ? "text-(--sme-muted)"
      : isGood
        ? "text-(--sme-green)"
        : "text-(--sme-red)";

  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 text-xs">
      <span className={`font-semibold ${color}`}>
        <span aria-hidden="true" className="mr-1 text-[9px]">
          {number > 0 ? "▲" : number < 0 ? "▼" : "●"}
        </span>
        <span className="sr-only">
          {number > 0 ? "Up " : number < 0 ? "Down " : "No change "}
        </span>
        {formatNumber(Math.abs(number), 1)}
        {suffix}
      </span>
      {label ? <span className="text-(--sme-muted)">{label}</span> : null}
    </span>
  );
}

// A small trend line. Days without a value leave a gap in the line.
export function SMESparkline({
  points,
  color,
  label,
  className = "h-9 w-20",
}) {
  const values = points.map((point) =>
    point.value === null ? null : Number(point.value),
  );
  const known = values.filter((value) => value !== null);

  if (known.length < 2) {
    return <span className="text-xs text-(--sme-muted)">—</span>;
  }

  const low = Math.min(...known);
  const spread = Math.max(...known) - low;
  const marks = values.map((value, index) =>
    value === null
      ? null
      : {
          x: 3 + (index / (values.length - 1)) * 94,
          y: spread === 0 ? 20 : 36 - ((value - low) / spread) * 32,
        },
  );
  const path = marks
    .map((mark, index) =>
      mark ? `${index > 0 && marks[index - 1] ? "L" : "M"}${mark.x} ${mark.y}` : "",
    )
    .join("");

  return (
    <svg
      aria-label={`${label}: ${formatNumber(known[0], 1)} to ${formatNumber(known.at(-1), 1)}`}
      className={className}
      preserveAspectRatio="none"
      role="img"
      viewBox="0 0 100 40"
    >
      <title>{`${label}: ${formatNumber(known[0], 1)} to ${formatNumber(known.at(-1), 1)}`}</title>
      <path
        d={path}
        fill="none"
        stroke={color}
        strokeLinejoin="round"
        strokeWidth="1.5"
        vectorEffect="non-scaling-stroke"
      />
      {marks.length <= 14
        ? marks.map((mark, index) =>
            mark ? (
              // A zero-length round line stays circular when stretched.
              <path
                d={`M${mark.x} ${mark.y}h0.001`}
                key={points[index].day}
                stroke={color}
                strokeLinecap="round"
                strokeWidth="4"
                vectorEffect="non-scaling-stroke"
              />
            ) : null,
          )
        : null}
    </svg>
  );
}

// The name is normally written beside the image. Pass `label` when it is not.
export function SMEProductImage({
  product,
  className = "size-9",
  label = "",
}) {
  const [failedUrl, setFailedUrl] = useState("");
  const [loadedUrl, setLoadedUrl] = useState("");
  const url = product.image_url;

  if (url && url !== failedUrl) {
    return (
      <img
        alt={label}
        className={`${className} shrink-0 rounded-md object-contain ${
          url === loadedUrl
            ? "bg-white"
            : "animate-pulse bg-(--sme-soft) text-transparent"
        }`}
        loading="lazy"
        onError={() => setFailedUrl(url)}
        onLoad={() => setLoadedUrl(url)}
        referrerPolicy="no-referrer"
        src={url}
      />
    );
  }

  return (
    <span
      className={`${className} grid shrink-0 place-items-center rounded-md`}
      data-tone="neutral"
    >
      <SMEIcon className="size-1/2" name="box" />
    </span>
  );
}

export function SMEScoreRing({ score, label, size = 40 }) {
  const radius = 17;
  const circumference = 2 * Math.PI * radius;
  const color = SCORE_COLORS[label] || "var(--sme-muted)";

  return (
    <svg
      aria-label={
        score === null
          ? "No score"
          : `Score ${score} of 100, ${SCORE_LABELS[label]}`
      }
      height={size}
      role="img"
      viewBox="0 0 40 40"
      width={size}
    >
      <circle
        cx="20"
        cy="20"
        fill="none"
        r={radius}
        stroke="var(--sme-line)"
        strokeWidth="2.5"
      />
      {score ? (
        <circle
          cx="20"
          cy="20"
          fill="none"
          r={radius}
          stroke={color}
          strokeDasharray={`${(score / 100) * circumference} ${circumference}`}
          strokeLinecap="round"
          strokeWidth="2.5"
          transform="rotate(-90 20 20)"
        />
      ) : null}
      <text
        dominantBaseline="central"
        fill={score === null ? "var(--sme-muted)" : "var(--sme-ink)"}
        fontSize="12"
        fontWeight="700"
        textAnchor="middle"
        x="20"
        y="20"
      >
        {score ?? "—"}
      </text>
    </svg>
  );
}

export function SMEDialog({ title, onClose, children, isWide = false }) {
  const dialogRef = useRef(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog.open) dialog.showModal();
    return () => dialog.close();
  }, []);

  return (
    <dialog
      aria-label={title}
      className={`m-auto ${
        isWide
          ? "w-[min(58rem,calc(100vw-2rem))]"
          : "w-[min(34rem,calc(100vw-2rem))]"
      } rounded-xl border border-(--sme-line) bg-(--sme-card) p-0 text-(--sme-ink) shadow-2xl backdrop:bg-slate-950/40`}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === dialogRef.current) onClose();
      }}
      ref={dialogRef}
    >
      <div className="p-5 sm:p-6">
        <header className="mb-4 flex items-start justify-between gap-4">
          <h2 className="text-lg font-bold">{title}</h2>
          <button
            aria-label="Close"
            className="text-(--sme-muted)"
            onClick={onClose}
            type="button"
          >
            <SMEIcon name="close" />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}

function DateRangePicker() {
  const { range, setRange } = useWorkspacePreferences();
  const containerRef = useRef(null);
  const [isOpen, setIsOpen] = useState(false);
  const [draft, setDraft] = useState(range);
  const error = getRangeError(draft);

  useEffect(() => {
    if (!isOpen) return undefined;

    function closeOutside(event) {
      if (!containerRef.current?.contains(event.target)) setIsOpen(false);
    }

    function closeOnEscape(event) {
      if (event.key === "Escape") setIsOpen(false);
    }

    document.addEventListener("mousedown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);

    return () => {
      document.removeEventListener("mousedown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [isOpen]);

  function apply(nextRange) {
    setRange(nextRange);
    setIsOpen(false);
  }

  return (
    <div className="relative" ref={containerRef}>
      <button
        aria-expanded={isOpen}
        className="sme-outline-button flex min-h-11 items-center gap-3 px-4 text-[13px]"
        onClick={() => {
          setDraft(range);
          setIsOpen((current) => !current);
        }}
        type="button"
      >
        <SMEIcon className="size-4.5" name="calendar" />
        {formatRange(range)}
        <SMEIcon className="size-3.5" name="chevronDown" />
      </button>

      {isOpen ? (
        <div className="sme-card absolute left-0 top-full z-40 mt-2 w-72 p-4 shadow-xl sm:left-auto sm:right-0">
          <div className="grid grid-cols-2 gap-2">
            {DATE_PRESETS.map((preset) => {
              const presetRange = buildRange(preset.days);

              return (
                <button
                  aria-pressed={
                    presetRange.start === range.start &&
                    presetRange.end === range.end
                  }
                  className="sme-outline-button min-h-9 text-xs"
                  key={preset.days}
                  onClick={() => apply(presetRange)}
                  type="button"
                >
                  {preset.label}
                </button>
              );
            })}
          </div>
          <form
            className="mt-4 grid gap-3 border-t border-(--sme-line) pt-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (!error) apply(draft);
            }}
          >
            {[
              ["start", "From"],
              ["end", "To"],
            ].map(([key, label]) => (
              <label className="text-xs font-medium" key={key}>
                {label}
                <input
                  className="sme-field mt-1"
                  max={getToday()}
                  onChange={(event) =>
                    setDraft({ ...draft, [key]: event.target.value })
                  }
                  type="date"
                  value={draft[key]}
                />
              </label>
            ))}
            {error ? (
              <p className="text-xs text-(--sme-red)" role="alert">
                {error}
              </p>
            ) : null}
            <button
              className="sme-primary-button min-h-10 text-sm"
              disabled={Boolean(error)}
              type="submit"
            >
              Apply dates
            </button>
          </form>
        </div>
      ) : null}
    </div>
  );
}

export function SMEPageHeader({ title, description, showDates = false }) {
  return (
    <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 className="text-[26px] font-bold leading-tight tracking-tight sm:text-[32px]">
          {title}
        </h1>
        <p className="mt-1.5 text-sm text-(--sme-muted)">{description}</p>
      </div>
      {showDates ? (
        <div className="flex flex-wrap items-center gap-3">
          <SMEMarketplaceFilters className="flex xl:hidden" />
          <DateRangePicker />
        </div>
      ) : null}
    </header>
  );
}
