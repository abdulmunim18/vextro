import { useCallback, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { PriceGuidanceCard } from "../components/BuyGuidance";
import ConsumerPriceChart from "../components/ConsumerPriceChart";
import MarketplaceMark from "../components/MarketplaceMark";
import PriceAlertDialog from "../components/PriceAlertDialog";
import PriceAlertsTable from "../components/PriceAlertsTable";
import ProductSearchBox from "../components/ProductSearchBox";
import {
  SMECard,
  SMEChange,
  SMEContent,
  SMEPageHeader,
  SMEProductImage,
} from "../components/SMEDashboardParts";
import SMEIcon from "../components/SMEIcon";
import { useSMERequest } from "../context/useSMERequest";
import { useWorkspacePreferences } from "../context/useWorkspacePreferences";
import {
  getConsumerAlerts,
  getMarketplaceOverview,
  getPriceTrend,
  getTrackedProducts,
} from "../services/consumerService";
import { formatRupees } from "../utils/consumerDisplay";
import { buildRange, formatDay, formatNumber } from "../utils/smeDashboard";

const RANGE_DAYS = [7, 14, 30, 60];
const ALERT_COUNT = 5;

function ProductSummary({ trend, onCreateAlert }) {
  const { product, current, platforms } = trend;

  return (
    <section className="sme-card sme-rise grid gap-5 p-5 md:grid-cols-[minmax(0,1fr)_auto]">
      <div className="flex items-center gap-5">
        <SMEProductImage className="size-28" product={product} />
        <div className="min-w-0">
          <Link
            className="text-xl font-bold leading-snug hover:text-(--sme-accent-text)"
            to={`/products/${product.id}`}
          >
            {product.name}
          </Link>
          {platforms.length > 0 ? (
            <p className="mt-3 flex w-fit flex-wrap items-center gap-x-3 gap-y-1 rounded-md bg-(--sme-soft) px-3 py-2 text-xs">
              Tracked on
              {platforms.map((platform) => (
                <span
                  className="flex items-center gap-1.5 font-medium"
                  key={platform.code}
                >
                  <MarketplaceMark
                    className="size-4"
                    code={platform.code}
                    name={platform.name}
                  />
                  {platform.name}
                </span>
              ))}
            </p>
          ) : null}
          <p className="mt-3 text-xs text-(--sme-muted)">
            Category: {product.category_name || "General"}
            <span aria-hidden="true" className="mx-3">
              |
            </span>
            Brand:{" "}
            <span className="text-(--sme-ink)">
              {product.brand_name || "Unbranded"}
            </span>
          </p>
        </div>
      </div>
      <div className="border-(--sme-line) md:border-l md:pl-8">
        <p className="text-xs text-(--sme-muted)">Current Lowest Price</p>
        <p className="mt-2 text-2xl font-bold">
          {current ? formatRupees(current.price, trend.currency) : "Out of stock"}
        </p>
        {current ? (
          <p className="mt-1 flex items-center gap-2 text-xs text-(--sme-green)">
            <span
              aria-hidden="true"
              className="size-1.5 rounded-full bg-current"
            />
            on {current.platform}
          </p>
        ) : null}
        <div className="mt-3 min-h-5">
          <SMEChange
            goodWhenDown
            label="vs 7 days ago"
            value={trend.week_change_percentage}
          />
        </div>
        <button
          className="sme-outline-button mt-2 flex min-h-9 items-center gap-2 px-3 text-xs"
          onClick={onCreateAlert}
          type="button"
        >
          <SMEIcon className="size-4" name="bell" />
          Set price alert
        </button>
      </div>
    </section>
  );
}

function Statistic({ icon, tone, label, value, detail }) {
  return (
    <div className="flex items-center gap-3 rounded-lg border border-(--sme-line) p-3">
      <span
        className="grid size-9 shrink-0 place-items-center rounded-full"
        data-tone={tone}
      >
        <SMEIcon className="size-5" name={icon} />
      </span>
      <div className="min-w-0">
        <p className="text-[11px] text-(--sme-muted)">{label}</p>
        <p className="text-sm font-bold">{value}</p>
        <p className="text-[11px] text-(--sme-muted)">{detail}</p>
      </div>
    </div>
  );
}

function PriceHistory({ request, trend }) {
  const { range, setRange } = useWorkspacePreferences();
  const days = trend?.period.days;
  const change = Number(trend?.change_percentage);

  return (
    <SMECard
      action={
        <div
          aria-label="History length"
          className="flex flex-wrap gap-2"
          role="group"
        >
          {RANGE_DAYS.map((option) => {
            const preset = buildRange(option);

            return (
              <button
                aria-pressed={
                  preset.start === range.start && preset.end === range.end
                }
                className="sme-outline-button min-h-8 w-14 text-xs"
                key={option}
                onClick={() => setRange(preset)}
                type="button"
              >
                {option}D
              </button>
            );
          })}
        </div>
      }
      info="The lowest in-stock price on each marketplace at the end of the day. Choose a marketplace to hide or show its line. A gap is a day with no in-stock price on record."
      title={`Price History (${days ?? "..."} Days)`}
    >
      <SMEContent request={request}>
        {trend ? (
          <>
            <ConsumerPriceChart byMarketplace className="h-72" trend={trend} />
            <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <Statistic
                detail="Average of daily lowest prices"
                icon="trend"
                label={`${days}-Day Average`}
                tone="purple"
                value={formatRupees(trend.average_price, trend.currency)}
              />
              <Statistic
                detail={
                  trend.lowest
                    ? formatDay(trend.lowest.day, { year: "numeric" })
                    : "No price"
                }
                icon="tag"
                label={`Lowest Price (${days} Days)`}
                tone="green"
                value={formatRupees(trend.lowest?.price, trend.currency)}
              />
              <Statistic
                detail={
                  trend.highest
                    ? formatDay(trend.highest.day, { year: "numeric" })
                    : "No price"
                }
                icon="alert"
                label={`Highest Price (${days} Days)`}
                tone="red"
                value={formatRupees(trend.highest?.price, trend.currency)}
              />
              <Statistic
                detail={
                  trend.change_amount === null
                    ? "No price"
                    : `${Number(trend.change_amount) < 0 ? "-" : "+"}${formatRupees(
                        Math.abs(Number(trend.change_amount)),
                        trend.currency,
                      )}`
                }
                icon="chart"
                label={`Price Change (${days} Days)`}
                tone={change > 0 ? "red" : "green"}
                value={
                  trend.change_percentage === null
                    ? "—"
                    : `${change > 0 ? "+" : ""}${formatNumber(change, 1)}%`
                }
              />
            </div>
            <p className="mt-4 text-xs text-(--sme-muted)">
              {trend.history_start
                ? `Recorded by VEXTRO since ${formatDay(trend.history_start, {
                    year: "numeric",
                  })}. The figures use the recorded days only.`
                : "VEXTRO has not recorded a price for this product yet."}
            </p>
          </>
        ) : null}
      </SMEContent>
    </SMECard>
  );
}

function InsightsBanner() {
  const request = useSMERequest(
    useCallback(() => getMarketplaceOverview(), []),
  );
  const overview = request.data;

  return (
    <section
      className="mt-5 flex flex-wrap items-center gap-5 rounded-[0.625rem] border border-(--sme-line) p-5"
      data-tone="purple"
    >
      <span className="grid size-12 place-items-center rounded-full bg-(--sme-card)">
        <SMEIcon className="size-7" name="chart" />
      </span>
      <div className="min-w-0 flex-1">
        <h2 className="text-sm font-bold text-(--sme-ink)">
          Track. Analyze. Decide Smart.
        </h2>
        <p className="mt-1 text-xs text-(--sme-muted)">
          {overview
            ? `VEXTRO tracks ${formatNumber(
                overview.total_listings,
              )} offers on ${overview.items
                .map((item) => item.name)
                .join(", ")}, so you can see when a price is good.`
            : "VEXTRO records marketplace prices, so you can see when a price is good."}
        </p>
      </div>
      <Link
        className="sme-primary-button flex min-h-10 items-center gap-4 px-5 text-sm"
        to="/recommendations"
      >
        Explore More Insights
        <SMEIcon className="size-4" name="arrowRight" />
      </Link>
    </section>
  );
}

export default function PriceTrendsPage() {
  const { range, platforms } = useWorkspacePreferences();
  const [searchParams, setSearchParams] = useSearchParams();
  const linkedId = Number(searchParams.get("product")) || null;
  // Null is closed; { product: null } lets the shopper pick the product.
  const [alertDialog, setAlertDialog] = useState(null);

  const trackedRequest = useSMERequest(
    useCallback(() => getTrackedProducts({}), []),
  );
  const alertsRequest = useSMERequest(
    useCallback(() => getConsumerAlerts(), []),
  );
  const tracked = trackedRequest.data?.items || [];
  const productId = linkedId || tracked[0]?.product.id || null;

  const trendRequest = useSMERequest(
    useCallback(
      () =>
        productId
          ? getPriceTrend(productId, {
              start_date: range.start,
              end_date: range.end,
              platforms,
            })
          : Promise.resolve(null),
      [productId, range, platforms],
    ),
  );
  const trend =
    trendRequest.data?.product.id === productId ? trendRequest.data : null;
  const alerts = alertsRequest.data?.items || [];
  const activeAlerts = alerts.filter((alert) => alert.is_active);

  function chooseProduct(id) {
    setSearchParams({ product: String(id) });
  }

  function handleAlertChange() {
    alertsRequest.reload();
    trackedRequest.reload();
  }

  return (
    <>
      <SMEPageHeader
        description="Track prices over time and see if now is a good time to buy."
        showDates
        title="Price History & Alerts"
      />

      <div className="mb-5 flex flex-wrap gap-3">
        <ProductSearchBox
          className="w-full min-w-0 sm:w-96"
          label="Choose a product"
          onChoose={(product) => chooseProduct(product.id)}
          placeholder="See the history of any product..."
        />
        {tracked.length > 0 ? (
          <label>
            <span className="sr-only">Your tracked products</span>
            <select
              className="sme-field !min-h-12 !w-64"
              onChange={(event) => chooseProduct(event.target.value)}
              value={
                tracked.some(({ product }) => product.id === productId)
                  ? productId
                  : ""
              }
            >
              <option disabled value="">
                Your tracked products
              </option>
              {tracked.map(({ product }) => (
                <option key={product.id} value={product.id}>
                  {product.name}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.36fr)_minmax(0,1fr)]">
        <div className="grid min-w-0 content-start gap-5">
          {productId ? (
            <>
              {trend ? (
                <ProductSummary
                  onCreateAlert={() =>
                    setAlertDialog({
                      product: {
                        ...trend.product,
                        lowest_price: trend.current?.price ?? null,
                      },
                    })
                  }
                  trend={trend}
                />
              ) : null}
              <PriceHistory
                request={{ ...trendRequest, data: trend }}
                trend={trend}
              />
            </>
          ) : (
            <div className="sme-card min-h-80 p-5">
              <SMEContent
                empty={
                  <>
                    <SMEIcon
                      className="mx-auto mb-3 size-10 text-(--sme-accent-text)"
                      name="trend"
                    />
                    Search for a product above to see its price history.
                  </>
                }
                isEmpty
                request={trackedRequest}
              />
            </div>
          )}
        </div>

        <div className="grid min-w-0 content-start gap-5">
          {productId ? <PriceGuidanceCard productId={productId} /> : null}
          <SMECard
            action={
              <button
                className="sme-outline-button flex min-h-9 items-center gap-2 px-3 text-xs !text-(--sme-accent-text)"
                onClick={() => setAlertDialog({ product: null })}
                type="button"
              >
                <SMEIcon className="size-4" name="plus" />
                Create New Alert
              </button>
            }
            title="Active Price Alerts"
          >
            <SMEContent
              empty="You have no active price alerts."
              isEmpty={activeAlerts.length === 0}
              request={alertsRequest}
            >
              <PriceAlertsTable
                alerts={activeAlerts.slice(0, ALERT_COUNT)}
                onChanged={handleAlertChange}
              />
            </SMEContent>
            <Link
              className="sme-link mt-4 flex items-center justify-center gap-2 text-xs"
              to="/alerts"
            >
              View All Alerts
              <SMEIcon className="size-4" name="arrowRight" />
            </Link>
          </SMECard>
        </div>
      </div>

      <InsightsBanner />

      {alertDialog ? (
        <PriceAlertDialog
          onClose={() => setAlertDialog(null)}
          onSaved={handleAlertChange}
          product={alertDialog.product}
        />
      ) : null}
    </>
  );
}
