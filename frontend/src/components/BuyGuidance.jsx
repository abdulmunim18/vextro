import { useCallback } from "react";
import { Link } from "react-router-dom";

import { useSMERequest } from "../context/useSMERequest";
import {
  getPersonalizedProductBuyGuidance,
  getProductPriceForecast,
} from "../services/catalogService";
import { getPriceTrend } from "../services/consumerService";
import {
  CONFIDENCE,
  describeGuidance,
  formatRupees,
} from "../utils/consumerDisplay";
import {
  MAXIMUM_RANGE_DAYS,
  buildRange,
  formatDay,
  formatNumber,
} from "../utils/smeDashboard";
import BuyTimeGuidanceCard from "./BuyTimeGuidanceCard";
import { SMEContent, SMEInfo } from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";

const INFO =
  "VEXTRO compares the cheapest in-stock offer with the prices recorded for that same offer. If you have an active alert, it uses your target instead. It is a rule and does not predict future prices.";

function ConfidenceBadge({ confidence }) {
  if (!confidence) return null;

  return (
    <span
      className="rounded-md px-2.5 py-1 text-xs font-medium"
      data-tone={confidence.tone}
    >
      {confidence.label}
    </span>
  );
}

function getLongestTrend(productId) {
  const range = buildRange(MAXIMUM_RANGE_DAYS);

  return getPriceTrend(productId, {
    start_date: range.start,
    end_date: range.end,
  });
}

function useGuidance(productId) {
  const request = useSMERequest(
    useCallback(() => {
      return Promise.all([
        getPersonalizedProductBuyGuidance(productId),
        getLongestTrend(productId),
        // A missing forecast must not hide the guidance.
        getProductPriceForecast(productId).catch(() => null),
      ]).then(([guidance, trend, forecast]) => ({
        guidance,
        trend,
        forecast,
      }));
    }, [productId]),
  );
  const guidance = request.data?.guidance;
  const advice = describeGuidance(guidance, request.data?.trend);

  return {
    request,
    guidance,
    advice,
    belowAverage: advice.belowAverage,
    confidence: guidance ? CONFIDENCE[guidance.confidence] : null,
    cheapestDay:
      request.data?.forecast?.status === "available"
        ? request.data.forecast.forecast.reduce((lowest, point) =>
            Number(point.predicted_price) < Number(lowest.predicted_price)
              ? point
              : lowest,
          )
        : null,
  };
}

// The guidance on the product page, with the same advice as the cards here.
export function ProductBuyGuidance({ guidance, productId }) {
  const { data, isLoading } = useSMERequest(
    useCallback(() => getLongestTrend(productId), [productId]),
  );

  if (!guidance || isLoading) return null;

  // Without a trend, the page still shows the rule's own answer.
  const advice = describeGuidance(guidance, data);
  const isChanged = advice.suggestion !== guidance.suggestion;

  return (
    <BuyTimeGuidanceCard
      guidance={
        isChanged
          ? {
              ...guidance,
              reasons: [advice.reason],
              suggestion: advice.suggestion,
            }
          : guidance
      }
    />
  );
}

// The tall recommendation card on the dashboard.
export function RecommendationCard({ product }) {
  return (
    <section className="sme-card flex min-w-0 flex-col bg-linear-to-b from-(--sme-accent-soft) to-(--sme-card) p-5">
      {product ? (
        <Recommendation key={product.id} product={product} />
      ) : (
        <>
          <h2 className="flex items-center gap-2 text-[15px] font-bold">
            <SMEIcon
              className="size-5 text-(--sme-accent-text)"
              name="sparkle"
            />
            Buy Recommendation
          </h2>
          <div className="grid flex-1 place-content-center justify-items-center py-8 text-center">
            <span
              className="grid size-24 place-items-center rounded-full"
              data-tone="purple"
            >
              <SMEIcon className="size-12" name="cart" />
            </span>
            <h3 className="mt-5 text-lg font-bold">Track a product first</h3>
            <p className="mt-2 text-sm leading-6 text-(--sme-muted)">
              Save a product or set a price alert to see if now is a good time
              to buy it.
            </p>
          </div>
          <Link
            className="sme-primary-button flex min-h-11 items-center justify-center gap-3 text-sm"
            to="/products"
          >
            Find a product
            <SMEIcon className="size-4" name="arrowRight" />
          </Link>
        </>
      )}
    </section>
  );
}

function Recommendation({ product }) {
  const { request, guidance, advice, confidence, belowAverage, cheapestDay } =
    useGuidance(product.id);

  return (
    <>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-[15px] font-bold">
          <SMEIcon
            className="size-5 text-(--sme-accent-text)"
            name="sparkle"
          />
          Buy Recommendation
          <SMEInfo alignEnd text={INFO} />
        </h2>
        <ConfidenceBadge confidence={confidence} />
      </header>
      <SMEContent request={request}>
        <div className="sme-rise grid flex-1 content-center justify-items-center py-6 text-center">
          <span
            className="relative grid size-24 place-items-center rounded-full"
            data-tone={advice.tone}
          >
            <SMEIcon className="size-12" name="cart" />
            {belowAverage >= 1 ? (
              <span className="absolute -bottom-1 -right-3 rounded-md bg-(--sme-accent) px-2 py-1 text-xs font-bold text-white">
                -{formatNumber(belowAverage)}%
              </span>
            ) : null}
          </span>
          <h3 className="mt-6 text-lg font-bold">{advice.title}</h3>
          <p className="mt-1 text-sm font-semibold">{product.name}</p>
          <p className="mt-2 text-sm leading-6 text-(--sme-muted)">
            {advice.reason}
          </p>
          {belowAverage >= 1 ? (
            <p className="mt-1 text-xs text-(--sme-green)">
              {formatNumber(belowAverage, 1)}% below its average daily price
            </p>
          ) : null}
        </div>
        <div className="mb-4 flex items-center gap-4 rounded-lg border border-(--sme-line) bg-(--sme-card) p-3">
          <SMEIcon
            className="size-6 shrink-0 text-(--sme-accent-text)"
            name={cheapestDay ? "calendar" : "tag"}
          />
          <div>
            <p className="text-xs text-(--sme-accent-text)">
              {cheapestDay ? "Lowest forecast price" : "Lowest recorded price"}
            </p>
            <p className="text-sm font-semibold">
              {cheapestDay
                ? `${formatRupees(cheapestDay.predicted_price)} on ${formatDay(
                    cheapestDay.forecast_date,
                  )}`
                : formatRupees(guidance?.recent_lowest_price)}
            </p>
          </div>
        </div>
      </SMEContent>
      <Link
        className="sme-primary-button flex min-h-11 items-center justify-center gap-3 text-sm"
        to={`/products/${product.id}#insights`}
      >
        View Product Insights
        <SMEIcon className="size-4" name="arrowRight" />
      </Link>
    </>
  );
}

// The wide guidance card on the price history page.
export function PriceGuidanceCard({ productId }) {
  return (
    <section className="sme-card bg-linear-to-b from-(--sme-accent-soft) to-(--sme-card) p-5">
      <PriceGuidance key={productId} productId={productId} />
    </section>
  );
}

function PriceGuidance({ productId }) {
  const { request, guidance, advice, confidence, belowAverage } =
    useGuidance(productId);

  return (
    <>
      <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-[15px] font-bold">
          Price Guidance
          <SMEInfo text={INFO} />
        </h2>
        <ConfidenceBadge confidence={confidence} />
      </header>
      <SMEContent request={request}>
        <div
          className="sme-rise flex items-center gap-5 rounded-lg border border-current/20 p-4"
          data-tone={advice.tone}
        >
          <span className="grid size-14 shrink-0 place-items-center rounded-full bg-(--sme-card)">
            <SMEIcon className="size-8" name={advice.icon} />
          </span>
          <div>
            <h3 className="text-base font-bold">{advice.title}</h3>
            <p className="mt-1 text-xs leading-5 text-(--sme-ink)">
              {advice.reason}
              {belowAverage >= 1
                ? ` The price is ${formatNumber(
                    belowAverage,
                    1,
                  )}% below its average daily price.`
                : ""}
            </p>
          </div>
        </div>
        <div className="mt-3 rounded-lg border border-(--sme-line) bg-(--sme-card) p-3 text-xs">
          <div className="flex items-center justify-between gap-3">
            <span>Confidence Level</span>
            <strong>{confidence?.label.replace(" Confidence", "")}</strong>
          </div>
          <div aria-hidden="true" className="mt-2 grid grid-cols-3 gap-1.5">
            {[1, 2, 3].map((step) => (
              <span
                className={`h-1.5 rounded-full ${
                  step <= (confidence?.steps ?? 0)
                    ? "bg-(--sme-accent)"
                    : "bg-(--sme-line)"
                }`}
                key={step}
              />
            ))}
          </div>
          <p className="mt-2 text-(--sme-muted)">
            {guidance?.observation_count} recorded in-stock prices over{" "}
            {guidance?.coverage_days}{" "}
            {guidance?.coverage_days === 1 ? "day" : "days"}
          </p>
        </div>
      </SMEContent>
      <Link
        className="sme-primary-button mt-3 flex min-h-10 items-center justify-center gap-3 text-sm"
        to={`/products/${productId}#insights`}
      >
        View Full Price Insight
        <SMEIcon className="size-4" name="arrowRight" />
      </Link>
    </>
  );
}
