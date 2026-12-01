import { formatNumber } from "./smeDashboard";

// Line colors for each marketplace, the same on every chart.
const MARKETPLACE_COLORS = {
  daraz: "var(--market-daraz)",
  priceoye: "var(--market-priceoye)",
  shophive: "var(--market-shophive)",
  jalal: "var(--market-jalal)",
};

const OTHER_COLORS = ["var(--market-other-1)", "var(--market-other-2)"];

export function getMarketplaceColor(code, index = 0) {
  return (
    MARKETPLACE_COLORS[code] || OTHER_COLORS[index % OTHER_COLORS.length]
  );
}

export function formatRupees(value, currency = "PKR") {
  if (value === null || value === undefined) return "—";
  return currency === "PKR"
    ? `Rs. ${formatNumber(value)}`
    : `${currency} ${formatNumber(value)}`;
}

export function formatCount(value) {
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 1,
    notation: "compact",
  })
    .format(Number(value) || 0)
    .toLowerCase();
}

export function formatRating(value) {
  return value === null || value === undefined
    ? null
    : Number(value).toFixed(1);
}

export function formatCapacityLabel(ram, storage) {
  return [
    ram ? `${ram}GB` : null,
    storage
      ? storage >= 1024
        ? `${storage / 1024}TB`
        : `${storage}GB`
      : null,
  ]
    .filter(Boolean)
    .join(", ");
}

// The price axis covers at least 5% of the price, so a change of a few rupees
// does not look like a crash.
export function getPriceDomain(prices) {
  const lowest = Math.min(...prices);
  const highest = Math.max(...prices);
  const middle = (lowest + highest) / 2;

  return prices.length === 0 || highest - lowest >= middle * 0.05
    ? ["auto", "auto"]
    : [Math.floor(middle * 0.975), Math.ceil(middle * 1.025)];
}

export function getDiscount(price, originalPrice) {
  const current = Number(price);
  const original = Number(originalPrice);
  if (!original || original <= current) return null;
  return Math.round(((original - current) / original) * 100) || null;
}

// What VEXTRO's price rule says, in the words the cards use. The rule reads
// recorded prices; it does not predict future ones.
export const GUIDANCE = {
  buy_now: { title: "Good time to buy!", tone: "green", icon: "check" },
  wait: { title: "Better to wait", tone: "orange", icon: "clock" },
  price_stable: { title: "Price is steady", tone: "blue", icon: "trend" },
  insufficient_data: {
    title: "Not enough data yet",
    tone: "neutral",
    icon: "info",
  },
};

// The advice and the average a card may show. The rule's own average mixes
// every model of a product, so the average here is of the product's lowest
// price each day. A price that never moved is not called a good time to buy.
export function describeGuidance(guidance, trend) {
  const current = Number(guidance?.current_lowest_price);
  const average = Number(trend?.average_price);
  const recordedDays = (trend?.points || []).filter(
    ({ lowest }) => lowest !== null,
  ).length;
  const isUnchanged =
    recordedDays > 0 &&
    Number(trend.lowest?.price) === Number(trend.highest?.price) &&
    Number(trend.lowest?.price) === current;

  return {
    belowAverage:
      current > 0 && average > current
        ? ((average - current) / average) * 100
        : 0,
    ...(guidance?.suggestion === "buy_now" &&
    !guidance.is_personalized &&
    isUnchanged
      ? {
          ...GUIDANCE.price_stable,
          suggestion: "price_stable",
          reason: `The lowest price was the same on every day in the last 90 days that VEXTRO has a price for (${recordedDays}).`,
        }
      : {
          ...(GUIDANCE[guidance?.suggestion] || GUIDANCE.insufficient_data),
          suggestion: guidance?.suggestion || "insufficient_data",
          reason: guidance?.reasons?.[0] || "",
        }),
  };
}

export const CONFIDENCE = {
  high: { label: "High Confidence", tone: "green", steps: 3 },
  medium: { label: "Medium Confidence", tone: "orange", steps: 2 },
  low: { label: "Low Confidence", tone: "neutral", steps: 1 },
};

export const ALERT_STATES = {
  active: { label: "Active", tone: "green" },
  reached: { label: "Reached", tone: "purple" },
  paused: { label: "Paused", tone: "neutral" },
};

export function getAlertState(alert) {
  if (!alert.is_active) return "paused";
  return alert.is_triggered ? "reached" : "active";
}
