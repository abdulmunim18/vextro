import { useCallback, useState } from "react";
import { Cell, Pie, PieChart, Tooltip } from "recharts";
import { useLocation, useSearchParams } from "react-router-dom";

import SMECompetitorMovements from "../components/SMECompetitorMovements";
import {
  SMECard,
  SMEChange,
  SMEContent,
  SMEInfo,
  SMEPageHeader,
  SMEScoreRing,
} from "../components/SMEDashboardParts";
import SMEIcon from "../components/SMEIcon";
import SMEPriceMovementChart from "../components/SMEPriceMovementChart";
import SMEPricingAdvisor from "../components/SMEPricingAdvisor";
import SMESkuComparison from "../components/SMESkuComparison";
import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { getPricingOverview } from "../services/smeDashboardService";
import {
  SCORE_LABELS,
  describeComparison,
  formatMoney,
  formatNumber,
} from "../utils/smeDashboard";

const NO_FILTERS = { recommendation: "", score: "", category: "" };

const SUMMARY_PARTS = [
  ["increase", "Increase Price", "var(--sme-series-3)"],
  ["hold", "Hold Price", "var(--sme-mark-blue)"],
  ["decrease", "Decrease Price", "var(--sme-series-1)"],
  ["at_risk", "At Risk", "var(--sme-series-2)"],
];

function scrollToId(id) {
  // Wait for the page to render anything the click has just changed.
  window.setTimeout(
    () => document.getElementById(id)?.scrollIntoView({ block: "start" }),
    0,
  );
}

function MetricCard({ icon, tone, ring, label, value, info, children }) {
  return (
    <article className="sme-card flex min-h-24 items-center gap-4 p-4">
      {ring || (
        <span
          className="grid size-14 shrink-0 place-items-center rounded-full"
          data-tone={tone}
        >
          <SMEIcon className="size-7" name={icon} />
        </span>
      )}
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-2">
          <p className="text-[11.5px] text-(--sme-muted)">{label}</p>
          <SMEInfo alignEnd text={info} />
        </div>
        <p className="mt-1 text-[22px] font-bold leading-none">{value}</p>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-x-3 text-xs text-(--sme-muted)">
          {children}
        </div>
      </div>
    </article>
  );
}

function RecommendationSummary({ request, onShow }) {
  const summary = request.data?.summary;
  const scored = summary ? summary.total - summary.no_data : 0;
  const parts = SUMMARY_PARTS.map(([key, label, color]) => ({
    key,
    label,
    color,
    count: summary?.[key] ?? 0,
  }));

  return (
    <SMECard
      info="Each SKU has one recommendation. At Risk means a price change alone does not solve the problem: the margin is too low to compete, or one competitor is far cheaper although you are near the average. Percentages leave out SKUs without enough data."
      title="Recommendation Summary"
    >
      <SMEContent
        empty={
          summary?.no_data
            ? `${summary.no_data} SKU(s) need a selling price or a competitor in stock.`
            : "Monitor a competitor to get price recommendations."
        }
        isEmpty={Boolean(summary) && scored === 0}
        request={request}
      >
        <div className="flex flex-wrap items-center justify-center gap-4">
          <div className="relative size-32">
            <PieChart height={128} width={128}>
              <Pie
                cx="50%"
                cy="50%"
                data={parts.filter((part) => part.count > 0)}
                dataKey="count"
                endAngle={-270}
                innerRadius={44}
                isAnimationActive={false}
                nameKey="label"
                outerRadius={63}
                startAngle={90}
                stroke="var(--sme-card)"
                strokeWidth={2}
              >
                {parts
                  .filter((part) => part.count > 0)
                  .map((part) => (
                    <Cell fill={part.color} key={part.key} />
                  ))}
              </Pie>
              <Tooltip
                contentStyle={{
                  background: "var(--sme-card)",
                  border: "1px solid var(--sme-line)",
                  borderRadius: 8,
                  fontSize: 12,
                }}
                itemStyle={{ color: "var(--sme-ink)" }}
                wrapperStyle={{ zIndex: 10 }}
              />
            </PieChart>
            <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
              <strong className="text-xl leading-none">{summary?.total}</strong>
              <span className="mt-1 text-[10px] text-(--sme-muted)">
                Total SKUs
              </span>
            </div>
          </div>
          <ul className="grid min-w-40 flex-1 gap-1 text-[11px]">
            {parts.map((part) => (
              <li key={part.key}>
                <button
                  className="flex min-h-7 w-full items-center justify-between gap-3 rounded px-1 hover:bg-(--sme-soft)"
                  disabled={part.count === 0}
                  onClick={() => onShow(part.key)}
                  type="button"
                >
                  <span className="flex items-center gap-2">
                    <span
                      aria-hidden="true"
                      className="size-2 rounded-full"
                      style={{ background: part.color }}
                    />
                    {part.label}
                  </span>
                  <span>
                    {part.count} (
                    {scored ? Math.round((part.count / scored) * 100) : 0}%)
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
        {summary?.no_data ? (
          <p className="mt-3 text-[11px] text-(--sme-muted)">
            {summary.no_data} more SKU(s) need a selling price or a competitor
            in stock.
          </p>
        ) : null}
        {summary?.opportunities ? (
          <button
            className="mt-4 flex items-center justify-between gap-3 rounded-md border border-(--sme-yellow-line) bg-(--sme-yellow-soft) p-3 text-left"
            onClick={() => onShow("opportunity")}
            type="button"
          >
            <span>
              <strong className="block text-[13px]">
                {summary.opportunities}{" "}
                {summary.opportunities === 1
                  ? "SKU has a pricing opportunity"
                  : "SKUs have pricing opportunities"}
              </strong>
              <span className="mt-0.5 block text-xs text-(--sme-muted)">
                Review recommendations to improve margins
              </span>
            </span>
            <SMEIcon
              className="size-4 shrink-0 text-(--sme-orange)"
              name="info"
            />
          </button>
        ) : null}
      </SMEContent>
    </SMECard>
  );
}

function getTip(item) {
  if (!item) return null;

  const { currency, name } = item.product;
  const ownPrice = Number(item.own_price);
  const isIncrease = item.recommendation === "increase";
  // The change that reaches each end of the suggested price range.
  const changes = [item.suggested_price_min, item.suggested_price_max]
    .map((price) => Math.abs(Number(price) - ownPrice))
    .sort((first, second) => first - second);
  const low = formatMoney(changes[0], currency);
  const high = formatMoney(changes[1], currency);
  const percentage = Number(item.price_gap_percentage);

  return (
    `Your '${name}' price is ${formatNumber(Math.abs(percentage), 1)}% ` +
    `${percentage > 0 ? "above" : "below"} market average. Consider ` +
    `${isIncrease ? "raising" : "reducing"} the price by ` +
    `${low === high ? low : `${low} – ${high}`} to ` +
    `${isIncrease ? "improve your margin" : "improve competitiveness"}.`
  );
}

function PricingAdvisor({ linkedProductId }) {
  const { organization, range, platforms } = useSMEWorkspace();
  const organizationId = organization.id;
  const [openProductId, setOpenProductId] = useState(linkedProductId);
  const [chartProductId, setChartProductId] = useState(linkedProductId);
  const [scenarioProductId, setScenarioProductId] = useState(null);
  const [filters, setFilters] = useState(NO_FILTERS);
  // A new key clears the table's search and page when a summary is opened.
  const [tableKey, setTableKey] = useState(0);

  const request = useSMERequest(
    useCallback(
      () =>
        getPricingOverview(organizationId, {
          start_date: range.start,
          end_date: range.end,
          platforms,
        }),
      [organizationId, range, platforms],
    ),
  );
  const pricing = request.data;
  const items = pricing?.items || [];
  const comparison = describeComparison(pricing?.period.days);
  const tip = items.find(
    (item) => item.product.business_product_id === pricing?.tip_product_id,
  );
  const charted =
    items.find(
      (item) => item.product.business_product_id === chartProductId,
    ) || items[0];

  function selectProduct(productId) {
    setOpenProductId(productId);
    // A closed row stays on the chart.
    if (productId) setChartProductId(productId);
  }

  function analyze(productId) {
    setScenarioProductId(productId);
    scrollToId("price-scenarios");
  }

  function showRecommendation(recommendation) {
    setFilters({ ...NO_FILTERS, recommendation });
    setTableKey((current) => current + 1);
    selectProduct(null);
    scrollToId("sku-comparison");
  }

  return (
    <>
      <SMEPageHeader
        description="Get data-driven pricing recommendations and monitor competitor movements in real-time."
        showDates
        title="Pricing Advisor & Competitor Watch"
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          info={`${
            pricing?.score_note || "Your prices against monitored competitors."
          } It uses current prices. The change shows how competitor price moves affected it, and appears only when the dates end today.`}
          label="Avg. Competitiveness Score"
          ring={
            <span className="shrink-0">
              <SMEScoreRing
                label={pricing?.average_score_label}
                score={pricing?.average_score ?? null}
                size={60}
              />
            </span>
          }
          value={
            <>
              {pricing?.average_score ?? "—"}
              <span className="ml-1.5 text-xs font-normal text-(--sme-muted)">
                /100
              </span>
            </>
          }
        >
          <span>
            {SCORE_LABELS[pricing?.average_score_label] || "No score yet"}
          </span>
          <SMEChange
            label={comparison}
            suffix=""
            value={pricing?.average_score_change}
          />
        </MetricCard>
        <MetricCard
          icon="calendar"
          info="Products with at least one competitor listing you monitor now, counted from the day the first one was added."
          label="Total SKUs Monitored"
          tone="purple"
          value={formatNumber(pricing?.monitored_skus)}
        >
          <SMEChange
            label={comparison}
            suffix=""
            value={pricing?.monitored_skus_change}
          />
        </MetricCard>
        <MetricCard
          icon="chart"
          info="Price changes recorded in the selected dates on the competitor listings you monitor now."
          label="Price Changes (All Competitors)"
          tone="orange"
          value={formatNumber(pricing?.price_changes)}
        >
          <SMEChange
            label={comparison}
            suffix=""
            value={pricing?.price_changes_change}
          />
        </MetricCard>
        <MetricCard
          icon="alert"
          info="SKUs where a price change alone does not solve the problem. Open a row to see why. The competitor report on the Reports page uses a simpler rule, so its count can differ."
          label="At Risk SKUs"
          tone="red"
          value={formatNumber(pricing?.at_risk_skus)}
        >
          {pricing?.at_risk_skus ? (
            <button
              className="hover:underline"
              onClick={() => showRecommendation("at_risk")}
              type="button"
            >
              Needs attention
            </button>
          ) : (
            <span>{pricing ? "None right now" : "—"}</span>
          )}
        </MetricCard>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,1fr)_362px]">
        <div className="grid min-w-0 content-start gap-5">
          <SMESkuComparison
            filters={filters}
            key={tableKey}
            onAnalyze={analyze}
            onFiltersChange={setFilters}
            onSelect={selectProduct}
            request={request}
            selectedProductId={openProductId}
          />
          <SMEPriceMovementChart
            items={items}
            onProductChange={setChartProductId}
            productId={charted?.product.business_product_id ?? null}
          />
        </div>

        <div className="grid content-start gap-5 md:grid-cols-2 xl:grid-cols-1">
          <RecommendationSummary
            onShow={showRecommendation}
            request={request}
          />
          <SMECompetitorMovements />
          <section
            className="rounded-[0.625rem] border border-(--sme-line) p-4 md:col-span-2 xl:col-span-1"
            data-tone="purple"
          >
            <h2 className="flex items-center gap-2 text-[15px] font-bold text-(--sme-ink)">
              <SMEIcon
                className="size-5 text-(--sme-accent-text)"
                name="bulb"
              />
              Pricing Advisor Tips
            </h2>
            <p className="mt-3 text-xs leading-5 text-(--sme-ink)">
              {getTip(tip) ||
                (request.error
                  ? "Tips are not available right now."
                  : pricing
                    ? "There is no suggested price change right now."
                    : "Loading...")}
            </p>
            {tip ? (
              <button
                className="mt-3 flex min-h-8 items-center gap-3 rounded border border-(--sme-accent-text) bg-(--sme-card) px-3 text-xs font-semibold"
                onClick={() => analyze(tip.product.business_product_id)}
                type="button"
              >
                View Detailed Analysis
                <SMEIcon className="size-4" name="arrowRight" />
              </button>
            ) : null}
          </section>
        </div>
      </div>

      <div className="sme-panels mt-5 scroll-mt-28" id="price-scenarios">
        <SMEPricingAdvisor
          initialProductId={scenarioProductId}
          key={scenarioProductId ?? "first"}
          organizationId={organizationId}
        />
      </div>
    </>
  );
}

// Opening a product from search or an alert starts the page afresh. Choosing
// rows does not change the URL, because every URL change scrolls to the top.
export default function SMEPricingAdvisorPage() {
  const { key } = useLocation();
  const [searchParams] = useSearchParams();

  return (
    <PricingAdvisor
      key={key}
      linkedProductId={Number(searchParams.get("product")) || null}
    />
  );
}
