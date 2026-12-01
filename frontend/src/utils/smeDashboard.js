// The backend starts and ends each reporting day in this timezone.
const REPORT_TIME_ZONE = "Asia/Karachi";

export const DATE_PRESETS = [
  { days: 7, label: "Last 7 days" },
  { days: 14, label: "Last 14 days" },
  { days: 30, label: "Last 30 days" },
  { days: 90, label: "Last 90 days" },
];

export const MAXIMUM_RANGE_DAYS = 90;

export const MARKETPLACE_FILTERS = [
  { code: "daraz", label: "Daraz" },
  { code: "priceoye", label: "PriceOye" },
];

export const SCORE_LABELS = {
  good: "Good",
  below_average: "Below Avg.",
  poor: "Poor",
};

export const RECOMMENDATIONS = {
  increase: { label: "Increase Price", tone: "green" },
  hold: { label: "Hold Price", tone: "blue" },
  decrease: { label: "Decrease Price", tone: "red" },
  at_risk: { label: "At Risk", tone: "orange" },
  no_data: { label: "Not enough data", tone: "neutral" },
};

export const ALERT_TYPES = {
  low_stock: { label: "Low stock", icon: "box", tone: "orange" },
  price_drop: { label: "Price drops", icon: "bell", tone: "red" },
  new_listing: { label: "New listings", icon: "scale", tone: "blue" },
  price_risk: { label: "Price risks", icon: "alert", tone: "purple" },
};

export function getToday() {
  // The Canadian locale formats a date as YYYY-MM-DD.
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: REPORT_TIME_ZONE,
  }).format(new Date());
}

export function shiftDate(value, days) {
  const date = new Date(`${value}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function buildRange(days) {
  const end = getToday();
  return { start: shiftDate(end, 1 - days), end };
}

export function countDays({ start, end }) {
  return (
    Math.round((new Date(end) - new Date(start)) / (24 * 60 * 60 * 1000)) + 1
  );
}

// Returns the reason a custom range cannot be used, or an empty string.
export function getRangeError({ start, end }) {
  if (!start || !end) return "Choose a start and an end date.";
  if (start > end) return "The start date cannot be later than the end date.";
  if (end > getToday()) return "The end date cannot be in the future.";
  if (countDays({ start, end }) > MAXIMUM_RANGE_DAYS) {
    return `Choose ${MAXIMUM_RANGE_DAYS} days or fewer.`;
  }
  return "";
}

export function formatDay(value, options = {}) {
  if (!value) return "";
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "2-digit",
    timeZone: "UTC",
    ...options,
  }).format(new Date(`${value}T00:00:00Z`));
}

export function formatRange({ start, end }) {
  return `${formatDay(start)} – ${formatDay(end, { year: "numeric" })}`;
}

export function formatNumber(value, maximumFractionDigits = 0) {
  if (value === null || value === undefined) return "—";
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  return new Intl.NumberFormat("en-US", { maximumFractionDigits }).format(
    number,
  );
}

export function formatMoney(value, currency = "PKR") {
  if (value === null || value === undefined) return "—";
  return `${currency} ${formatNumber(value)}`;
}

export function formatSigned(value, maximumFractionDigits = 1) {
  const number = Number(value);
  return `${number > 0 ? "+" : ""}${formatNumber(
    number,
    maximumFractionDigits,
  )}`;
}

export function formatTimeAgo(value) {
  // Stock alerts describe the present and have no event time.
  if (!value) return "Now";
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(value)) / 60000));
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

export function describeComparison(days) {
  return days === 7 ? "vs last 7 days" : `vs previous ${days} days`;
}

// Page numbers to show, with null where numbers are skipped.
export function getPageNumbers(page, pageCount) {
  if (pageCount <= 5) {
    return Array.from({ length: pageCount }, (_, index) => index + 1);
  }
  const pages = [
    ...new Set([1, page - 1, page, page + 1, pageCount]),
  ].filter((number) => number >= 1 && number <= pageCount);
  return pages.flatMap((number, index) =>
    index > 0 && number - pages[index - 1] > 1 ? [null, number] : [number],
  );
}
