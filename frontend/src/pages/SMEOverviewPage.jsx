import { useCallback } from "react";
import { Link } from "react-router-dom";

import SMEAlertRows from "../components/SMEAlertRows";
import {
  SMECard,
  SMEChange,
  SMEContent,
  SMEInfo,
  SMEPageHeader,
  SMEProductImage,
  SMESparkline,
} from "../components/SMEDashboardParts";
import SMEDemandForecast from "../components/SMEDemandForecast";
import SMEIcon from "../components/SMEIcon";
import SMEMarketSnapshot from "../components/SMEMarketSnapshot";
import SMEReorderRecommendations from "../components/SMEReorderRecommendations";
import SMETopProductsTable from "../components/SMETopProductsTable";
import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { getDashboard } from "../services/smeDashboardService";
import {
  describeComparison,
  formatDay,
  formatMoney,
  formatSigned,
  formatNumber,
} from "../utils/smeDashboard";

const METRICS = [
  ["tracked_skus", "Tracked SKUs", "bag", "purple", "var(--sme-accent-text)", "/sme/inventory#products"],
  ["competitor_listings", "Competitor Listings", "scale", "blue", "var(--sme-blue)", "/sme/competitors"],
  ["low_stock_items", "Low Stock Items", "box", "orange", "var(--sme-orange)", "/sme/inventory"],
  ["pricing_alerts", "Pricing Alerts", "bell", "red", "var(--sme-red)", "/sme/alerts?type=price_risk"],
];

function MetricCard({ metric, definition, days }) {
  const [, label, icon, tone, color, to] = definition;

  return (
    <article className="sme-card min-h-28 p-4">
      <div className="flex items-center gap-4">
        <span
          className="grid size-13 shrink-0 place-items-center rounded-full"
          data-tone={tone}
        >
          <SMEIcon className="size-7" name={icon} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <Link
              className="text-[13px] text-(--sme-muted) hover:underline"
              to={to}
            >
              {label}
            </Link>
            <SMEInfo alignEnd text={metric.note} />
          </div>
          <p className="mt-1 text-2xl font-bold leading-tight tabular-nums">
            {formatNumber(metric.value)}
          </p>
        </div>
      </div>
      <div className="mt-1 flex min-h-9 items-center justify-between gap-2">
          {metric.previous_value === null ? (
            <span className="text-xs text-(--sme-muted)">
              Current level, no history
            </span>
          ) : metric.change_percentage === null ? (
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
          {metric.trend.length > 1 ? (
            <SMESparkline
              color={color}
              label={`${label} trend`}
              points={metric.trend}
            />
          ) : null}
      </div>
    </article>
  );
}

function SetupSteps({ dashboard }) {
  const steps = [
    [
      "Add your products",
      "Include cost, selling price, stock and reorder level.",
      "/sme/inventory#products",
      dashboard.metrics.tracked_skus.value > 0,
    ],
    [
      "Choose competitor listings",
      "Price gaps, scores and price alerts use these listings.",
      "/sme/competitors",
      dashboard.metrics.competitor_listings.value > 0,
    ],
    [
      "Import your sales",
      "Forecasts, top products and reorder quantities use your sales.",
      "/sme/integrations#sales-import",
      dashboard.latest_sale_date !== null,
    ],
  ];

  if (steps.every(([, , , isDone]) => isDone)) return null;

  return (
    <section className="sme-card mb-5 p-5">
      <h2 className="text-[15px] font-bold">Set up your dashboard</h2>
      <p className="mt-1 text-sm text-(--sme-muted)">
        Only your real data is shown here, so a card stays empty until its step
        is done.
      </p>
      <ol className="mt-4 grid gap-3 md:grid-cols-3">
        {steps.map(([title, description, to, isDone], index) => (
          <li key={title}>
            <Link
              className="sme-outline-button flex h-full gap-3 p-4"
              to={to}
            >
              <span
                className="grid size-7 shrink-0 place-items-center rounded-full text-xs font-bold"
                data-tone={isDone ? "green" : "purple"}
              >
                {isDone ? (
                  <SMEIcon className="size-4" name="check" />
                ) : (
                  index + 1
                )}
              </span>
              <span>
                <strong className="block text-sm">
                  {title}
                  {isDone ? <span className="sr-only"> (done)</span> : null}
                </strong>
                <span className="mt-1 block text-xs font-normal leading-5 text-(--sme-muted)">
                  {description}
                </span>
              </span>
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}

function PricingGapCard({ request }) {
  const gaps = request.data?.pricing_gaps || [];

  return (
    <SMECard
      action={
        <Link className="sme-link text-xs" to="/sme/reports#competitors">
          View full report
        </Link>
      }
      info="Your current price against the lowest competitor in stock that you monitor, largest gap first. The trend shows that lowest price over the selected dates."
      title="Competitor Pricing Gap"
    >
      <SMEContent
        empty="Add a selling price and monitor a competitor that is in stock to compare prices."
        isEmpty={gaps.length === 0}
        request={request}
      >
        <div className="flex-1 relative overflow-x-auto">
          <table className="w-full min-w-[390px] text-[11px]">
            <thead>
              <tr className="border-y border-(--sme-line) bg-(--sme-soft) text-[10px]">
                <th className="whitespace-nowrap px-1.5 py-2.5 text-left font-semibold">Product</th>
                <th className="whitespace-nowrap px-1.5 py-2.5 text-right font-semibold">
                  You (PKR)
                </th>
                <th className="whitespace-nowrap px-1.5 py-2.5 text-left font-semibold">
                  Lowest Competitor
                </th>
                <th className="whitespace-nowrap px-1.5 py-2.5 text-right font-semibold">
                  Price Gap
                </th>
                <th className="whitespace-nowrap px-1.5 py-2.5 text-right font-semibold">Trend</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-(--sme-line)">
              {gaps.map((gap) => {
                const percentage = Number(gap.price_gap_percentage);
                const color =
                  percentage > 0
                    ? "var(--sme-red)"
                    : percentage < 0
                      ? "var(--sme-green)"
                      : "var(--sme-muted)";

                return (
                  <tr key={gap.product.business_product_id}>
                    <td className="px-1.5 py-2">
                      <Link
                        className="flex items-center gap-2.5 font-semibold hover:underline"
                        to={`/sme/pricing-advisor?product=${gap.product.business_product_id}`}
                      >
                        <SMEProductImage
                          className="size-8"
                          product={gap.product}
                        />
                        <span className="line-clamp-2">{gap.product.name}</span>
                      </Link>
                    </td>
                    <td className="whitespace-nowrap px-1.5 py-2 text-right text-(--sme-muted)">
                      {formatMoney(gap.own_price, gap.product.currency)}
                    </td>
                    <td className="px-1.5 py-2">
                      <span className="block whitespace-nowrap">
                        {formatMoney(
                          gap.lowest_competitor_price,
                          gap.product.currency,
                        )}
                      </span>
                      <span className="text-(--sme-muted)">
                        {gap.lowest_competitor_platform}
                      </span>
                    </td>
                    <td className="px-1.5 py-2 text-right font-semibold" style={{ color }}>
                      {formatSigned(percentage)}%
                    </td>
                    <td className="px-1.5 py-2">
                      <span className="flex justify-end">
                        <SMESparkline
                          className="h-6 w-10"
                          color={color}
                          label="Lowest competitor price"
                          points={gap.trend}
                        />
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </SMEContent>
      <Link
        className="mt-4 grid min-h-9 place-items-center rounded-md border border-(--sme-accent-text) text-sm font-semibold text-(--sme-accent-text) hover:bg-(--sme-accent-soft)"
        to="/sme/competitors"
      >
        View All Competitors
      </Link>
    </SMECard>
  );
}

export default function SMEOverviewPage() {
  const { organization, range, platforms } = useSMEWorkspace();
  const organizationId = organization.id;
  const request = useSMERequest(
    useCallback(
      () =>
        getDashboard(organizationId, {
          start_date: range.start,
          end_date: range.end,
          platforms,
        }),
      [organizationId, range, platforms],
    ),
  );
  const dashboard = request.data;
  const days = dashboard?.period.days;

  return (
    <>
      <SMEPageHeader
        description="Real-time insights to help you price competitively, manage inventory risk, and grow profitably."
        showDates
        title="SME Dashboard"
      />

      {dashboard ? <SetupSteps dashboard={dashboard} /> : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4 xl:gap-5">
        {METRICS.map((definition) =>
          dashboard ? (
            <MetricCard
              days={days}
              definition={definition}
              key={definition[0]}
              metric={dashboard.metrics[definition[0]]}
            />
          ) : (
            <div className="sme-card min-h-28 p-4" key={definition[0]}>
              <p className="text-[13px] text-(--sme-muted)">{definition[1]}</p>
              <p className="mt-3 text-sm text-(--sme-muted)">
                {request.error ? "Not available" : "Loading..."}
              </p>
            </div>
          ),
        )}
      </div>

      <div className="mt-5 grid gap-4 xl:grid-cols-[minmax(0,1.24fr)_minmax(0,1.05fr)_minmax(0,1fr)] xl:gap-5">
        <PricingGapCard request={request} />
        <SMEDemandForecast />
        <SMEReorderRecommendations limit={3} />
      </div>

      <div className="mt-5 grid gap-4 lg:grid-cols-2 xl:grid-cols-[minmax(0,1.05fr)_minmax(0,1.24fr)_minmax(0,1fr)] xl:gap-5">
        <SMECard
          action={
            <Link className="sme-link text-xs" to="/sme/alerts">
              View all
            </Link>
          }
          title="Recent Alerts"
        >
          <SMEContent
            empty="There are no alerts for these dates."
            isEmpty={dashboard?.recent_alerts.length === 0}
            request={request}
          >
            <SMEAlertRows alerts={dashboard?.recent_alerts || []} />
          </SMEContent>
        </SMECard>

        <SMECard
          action={
            <Link className="sme-link text-xs" to="/sme/top-products">
              View all
            </Link>
          }
          title="Top Performing Products"
        >
          <SMEContent
            empty={
              dashboard?.latest_sale_date
                ? `There are no sales in these dates. Your last imported sale was on ${formatDay(
                    dashboard.latest_sale_date,
                    { year: "numeric" },
                  )}.`
                : "Import your sales to see your best products."
            }
            isEmpty={dashboard?.top_products.length === 0}
            request={request}
          >
            <SMETopProductsTable
              days={days}
              items={dashboard?.top_products || []}
            />
          </SMEContent>
        </SMECard>

        <SMEMarketSnapshot
          className="lg:col-span-2 xl:col-span-1"
          request={request}
          showLink
        />
      </div>
    </>
  );
}
