import { useCallback, useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../context/useAuth";
import { useSMERequest } from "../context/useSMERequest";
import { useWorkspacePreferences } from "../context/useWorkspacePreferences";
import {
  getConsumerDashboard,
  getPriceDrops,
  getPriceTrend,
  getTrackedProducts,
} from "../services/consumerService";
import { readSavedComparisons } from "../utils/savedComparisons";
import {
  buildRange,
  describeComparison,
  formatDay,
  shiftDate,
} from "../utils/smeDashboard";
import { RecommendationCard } from "./BuyGuidance";
import ConsumerPriceChart from "./ConsumerPriceChart";
import CountUp from "./CountUp";
import PriceDropList from "./PriceDropList";
import {
  SMECard,
  SMEChange,
  SMEContent,
  SMEInfo,
  SMEPageHeader,
  SMESparkline,
} from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";

const TREND_DAYS = [7, 14, 30, 60, 90];
const DROP_COUNT = 3;

const METRICS = [
  ["tracked_products", "Tracked Products", "bag", "purple", "var(--sme-accent-text)", "/tracked-products"],
  ["active_alerts", "Active Alerts", "bell", "orange", "var(--sme-orange)", "/alerts"],
  ["price_drops", "Price Drops", "tag", "green", "var(--sme-green)", "/reports"],
  ["saved_comparisons", "Saved Comparisons", "scale", "blue", "var(--sme-blue)", "/compare"],
];

// Saved comparisons live in this browser, so they are counted here the same
// way the server counts the other cards.
function buildComparisonMetric(userId, period) {
  const days = readSavedComparisons(userId).map((entry) =>
    new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Karachi" }).format(
      new Date(entry.savedAt),
    ),
  );
  const countUntil = (day) => days.filter((saved) => saved <= day).length;
  const value = countUntil(period.end_date);
  const previous = countUntil(period.previous_end_date);

  return {
    value,
    change_percentage:
      previous > 0 ? ((value - previous) / previous) * 100 : null,
    trend: Array.from({ length: period.days }, (_, index) => {
      const day = shiftDate(period.start_date, index);
      return { day, value: countUntil(day) };
    }),
    note: "Comparisons you saved. They are kept in this browser only.",
  };
}

function MetricCard({ definition, metric, days, index }) {
  const [, label, icon, tone, color, to] = definition;

  return (
    <article
      className="sme-card sme-lift sme-rise relative p-4"
      style={{ animationDelay: `${index * 60}ms` }}
    >
      <div className="flex items-center gap-4">
        <span
          className="grid size-14 shrink-0 place-items-center rounded-full"
          data-tone={tone}
        >
          <SMEIcon className="size-7" name={icon} />
        </span>
        <div className="min-w-0">
          <Link
            className="text-[13px] text-(--sme-muted) after:absolute after:inset-0"
            to={to}
          >
            {label}
          </Link>
          <p className="mt-0.5 text-[26px] font-bold leading-tight tabular-nums">
            <CountUp value={metric.value} />
          </p>
        </div>
        <span className="relative z-10 ml-auto self-start">
          <SMEInfo alignEnd text={metric.note} />
        </span>
      </div>
      <div className="mt-2 flex min-h-9 items-center justify-between gap-2">
        {metric.change_percentage === null ? (
          <span className="text-xs text-(--sme-muted)">
            {metric.value === 0 ? "No change" : "New"}{" "}
            {describeComparison(days)}
          </span>
        ) : (
          <SMEChange
            label={describeComparison(days)}
            value={metric.change_percentage}
          />
        )}
        <SMESparkline
          color={color}
          label={`${label} trend`}
          points={metric.trend}
        />
      </div>
    </article>
  );
}

function RecentPriceDrops({ hasTracked }) {
  const { range, platforms } = useWorkspacePreferences();
  const [choice, setChoice] = useState(null);
  // Someone who tracks nothing yet sees the market first.
  const scope = choice ?? (hasTracked ? "tracked" : "market");
  const request = useSMERequest(
    useCallback(
      () =>
        getPriceDrops({
          scope,
          start_date: range.start,
          end_date: range.end,
          platforms,
          limit: DROP_COUNT,
        }),
      [scope, range, platforms],
    ),
  );
  const drops = request.data?.items || [];

  return (
    <SMECard
      action={
        <Link
          className="sme-link text-xs"
          to={`/reports?scope=${scope}`}
        >
          View all
        </Link>
      }
      title="Recent Price Drops"
    >
      <div
        aria-label="Which price drops to show"
        className="mb-1 grid grid-cols-2 gap-1 rounded-md bg-(--sme-soft) p-1"
        role="group"
      >
        {[
          ["tracked", "My products"],
          ["market", "Market"],
        ].map(([key, label]) => (
          <button
            aria-pressed={scope === key}
            className={`min-h-8 rounded text-xs transition ${
              scope === key
                ? "bg-(--sme-card) font-semibold text-(--sme-accent-text) shadow-sm"
                : "text-(--sme-muted)"
            }`}
            key={key}
            onClick={() => setChoice(key)}
            type="button"
          >
            {label}
          </button>
        ))}
      </div>
      <SMEContent
        empty={
          scope === "tracked"
            ? hasTracked
              ? "Your tracked products have no price drops in these dates."
              : "Track a product to see its price drops here."
            : "No price drops were recorded in these dates."
        }
        isEmpty={drops.length === 0}
        request={request}
      >
        <PriceDropList
          className="flex-1 divide-y divide-(--sme-line)"
          drops={drops}
        />
      </SMEContent>
      <Link
        className="sme-outline-button mt-3 flex min-h-10 items-center justify-center gap-2 !border-(--sme-accent-text) text-sm !font-semibold !text-(--sme-accent-text)"
        to="/products"
      >
        <SMEIcon className="size-4.5" name="plus" />
        Track More Products
      </Link>
    </SMECard>
  );
}

function TrendChart({ productId, days, platform }) {
  const request = useSMERequest(
    useCallback(() => {
      const range = buildRange(days);
      return getPriceTrend(productId, {
        start_date: range.start,
        end_date: range.end,
        platforms: platform ? [platform] : [],
      });
    }, [productId, days, platform]),
  );
  const trend = request.data;

  return (
    <SMEContent request={request}>
      {trend ? (
        <>
          <p className="mb-2 flex items-center gap-2 text-xs">
            <span
              aria-hidden="true"
              className="h-0.5 w-5 bg-(--sme-accent-text)"
            />
            Lowest in-stock price each day
          </p>
          <ConsumerPriceChart className="h-72" trend={trend} />
          <p className="mt-2 text-[11px] text-(--sme-muted)">
            {trend.history_start
              ? `VEXTRO has recorded this price since ${formatDay(
                  trend.history_start,
                  { year: "numeric" },
                )}.`
              : "VEXTRO has not recorded a price for this product yet."}
          </p>
        </>
      ) : null}
    </SMEContent>
  );
}

function PriceTrendCard({ request, products, selected, onSelect }) {
  const [days, setDays] = useState(30);
  const [platform, setPlatform] = useState("");

  return (
    <SMECard
      action={
        selected ? (
          <div className="flex flex-wrap gap-2">
            <label>
              <span className="sr-only">Product on the chart</span>
              <select
                className="sme-field !min-h-9 !w-44 !px-2 !text-xs"
                onChange={(event) => onSelect(Number(event.target.value))}
                value={selected.id}
              >
                {products.map(({ product }) => (
                  <option key={product.id} value={product.id}>
                    {product.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span className="sr-only">Marketplace on the chart</span>
              <select
                className="sme-field !min-h-9 !w-32 !px-2 !text-xs"
                onChange={(event) => setPlatform(event.target.value)}
                value={platform}
              >
                <option value="">All stores</option>
                <option value="daraz">Daraz</option>
                <option value="priceoye">PriceOye</option>
                <option value="shophive">Shophive</option>
              </select>
            </label>
          </div>
        ) : null
      }
      info="The lowest in-stock price at the end of each day. A gap is a day with no in-stock price on record."
      title={`${days}-Day Price Trend`}
    >
      <SMEContent
        empty={
          <>
            <SMEIcon
              className="mx-auto mb-3 size-10 text-(--sme-accent-text)"
              name="trend"
            />
            <p>Save a product or set a price alert to see its trend.</p>
            <Link className="sme-link mt-2 inline-block" to="/products">
              Find a product
            </Link>
          </>
        }
        isEmpty={products.length === 0}
        request={request}
      >
        {selected ? (
          <TrendChart
            days={days}
            key={selected.id}
            platform={platform}
            productId={selected.id}
          />
        ) : null}
        <div
          aria-label="Trend length"
          className="mt-3 flex flex-wrap justify-center gap-2"
          role="group"
        >
          {TREND_DAYS.map((option) => (
            <button
              aria-pressed={option === days}
              className="sme-outline-button min-h-8 w-14 text-xs"
              key={option}
              onClick={() => setDays(option)}
              type="button"
            >
              {option}D
            </button>
          ))}
        </div>
      </SMEContent>
    </SMECard>
  );
}

export default function ConsumerDashboard() {
  const { user } = useAuth();
  const { range, platforms } = useWorkspacePreferences();
  const [chosenProductId, setChosenProductId] = useState(null);

  const request = useSMERequest(
    useCallback(
      () =>
        getConsumerDashboard({
          start_date: range.start,
          end_date: range.end,
          platforms,
        }),
      [range, platforms],
    ),
  );
  const trackedRequest = useSMERequest(
    useCallback(() => getTrackedProducts({ platforms }), [platforms]),
  );
  const dashboard = request.data;
  const tracked = trackedRequest.data?.items || [];
  const selected = (
    tracked.find(({ product }) => product.id === chosenProductId) || tracked[0]
  )?.product;
  const metrics = dashboard
    ? {
        ...dashboard.metrics,
        saved_comparisons: buildComparisonMetric(user.id, dashboard.period),
      }
    : null;
  const firstName = user?.full_name?.trim().split(/\s+/)[0] || "there";

  return (
    <>
      <SMEPageHeader
        description={`Welcome back, ${firstName}! Here's what's happening with your tracked products.`}
        showDates
        title="Consumer Dashboard"
      />

      {request.error ? (
        <div className="sme-card">
          <SMEContent request={request} />
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4 xl:gap-5">
          {METRICS.map((definition, index) =>
            metrics ? (
              <MetricCard
                days={dashboard.period.days}
                definition={definition}
                index={index}
                key={definition[0]}
                metric={metrics[definition[0]]}
              />
            ) : (
              <div
                aria-label={`Loading ${definition[1]}`}
                className="sme-card h-32 animate-pulse"
                key={definition[0]}
                role="status"
              />
            ),
          )}
        </div>
      )}

      <div className="mt-5 grid gap-4 lg:grid-cols-2 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)_minmax(0,1.03fr)] xl:gap-5">
        {trackedRequest.data || trackedRequest.error ? (
          <RecentPriceDrops hasTracked={tracked.length > 0} />
        ) : (
          <div className="sme-card min-h-96 animate-pulse" />
        )}
        <PriceTrendCard
          onSelect={setChosenProductId}
          products={tracked}
          request={trackedRequest}
          selected={selected}
        />
        <div className="grid lg:col-span-2 xl:col-span-1">
          <RecommendationCard product={selected} />
        </div>
      </div>
    </>
  );
}
