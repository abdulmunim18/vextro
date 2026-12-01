import { Link } from "react-router-dom";

import { formatNumber } from "../utils/smeDashboard";
import { SMECard, SMEChange, SMEContent } from "./SMEDashboardParts";

function formatPlatforms(platforms) {
  if (platforms.length === 0) return "No marketplace data is available yet.";
  if (platforms.length === 1) return `Data aggregated from ${platforms[0]}`;
  return `Data aggregated from ${platforms.slice(0, -1).join(", ")} & ${platforms.at(-1)}`;
}

// `request` is a dashboard request, so pages can share one response.
export default function SMEMarketSnapshot({
  request,
  showLink = false,
  className = "",
  id,
}) {
  const snapshot = request.data?.market_snapshot;
  const days = request.data?.period.days;
  const isThisWeek = days === 7 && request.data?.period.is_current;
  const discount = snapshot?.average_discount_percentage;
  const outOfStock = snapshot?.out_of_stock_percentage;

  function percentage(metric, prefix = "") {
    if (!metric || metric.value === null) return "—";
    const isZero = Number(metric.value) === 0;
    return `${isZero ? "" : prefix}${formatNumber(metric.value, 1)}%`;
  }

  return (
    <SMECard
      action={
        showLink ? (
          <Link className="sme-link text-xs" to="/sme/reports#market">
            View report
          </Link>
        ) : null
      }
      className={className}
      id={id}
      info="Covers every listing VEXTRO tracks on the selected marketplaces, not only the ones you monitor. Discount and stock changes are in percentage points and compare only listings that were already tracked at the start of the dates. New listings leave out the first crawl of a marketplace category."
      title="Market Snapshot"
    >
      <SMEContent
        empty="No marketplace listings match the selected marketplaces."
        isEmpty={snapshot?.listings_count === 0}
        request={request}
      >
        <dl className="flex-1 divide-y divide-(--sme-line) border-y border-(--sme-line) text-xs">
          {[
            [
              "Average Discount Across Market",
              percentage(discount, "-"),
              <SMEChange key="change" suffix=" pts" value={discount?.change} />,
            ],
            [
              "Out of Stock Rate (Market)",
              percentage(outOfStock),
              <SMEChange
                goodWhenDown
                key="change"
                suffix=" pts"
                value={outOfStock?.change}
              />,
            ],
            [
              `New Listings (${isThisWeek ? "This Week" : `${days} Days`})`,
              formatNumber(snapshot?.new_listings),
              <SMEChange
                key="change"
                value={snapshot?.new_listings_change_percentage}
              />,
            ],
          ].map(([label, value, change]) => (
            <div
              className="grid grid-cols-[minmax(0,1fr)_auto_5rem] items-center gap-3 py-3.5"
              key={label}
            >
              <dt className="text-(--sme-muted)">{label}</dt>
              <dd className="font-semibold">{value}</dd>
              <dd className="text-right">{change}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-[11px] leading-4 text-(--sme-muted)">
          {formatPlatforms(snapshot?.platforms || [])}
        </p>
      </SMEContent>
    </SMECard>
  );
}
