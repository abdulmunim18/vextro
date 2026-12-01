import { useCallback } from "react";
import { Link } from "react-router-dom";

import CountUp from "../components/CountUp";
import MarketplaceMark from "../components/MarketplaceMark";
import {
  SMEContent,
  SMEPageHeader,
} from "../components/SMEDashboardParts";
import SMEIcon from "../components/SMEIcon";
import { useSMERequest } from "../context/useSMERequest";
import { getMarketplaceOverview } from "../services/consumerService";
import { getMarketplaceColor } from "../utils/consumerDisplay";
import { formatNumber, formatTimeAgo } from "../utils/smeDashboard";

export default function MarketplacesPage() {
  const request = useSMERequest(
    useCallback(() => getMarketplaceOverview(), []),
  );
  const { items = [], total_listings: total = 0 } = request.data || {};

  return (
    <>
      <SMEPageHeader
        description="The stores VEXTRO compares, and how much it tracks on each one."
        title="Platforms"
      />
      <SMEContent
        empty="No marketplace data is available yet."
        isEmpty={items.length === 0}
        request={request}
      >
        <ul className="grid gap-4 lg:grid-cols-2">
          {items.map((item, index) => {
            const stockShare = Math.round(
              (item.available_listings / item.listings) * 100,
            );

            return (
              <li
                className="sme-card sme-lift sme-rise p-5"
                key={item.code}
                style={{ animationDelay: `${index * 60}ms` }}
              >
                <div className="flex items-center gap-4">
                  <MarketplaceMark
                    className="size-12"
                    code={item.code}
                    name={item.name}
                  />
                  <div className="min-w-0 flex-1">
                    <h2 className="text-lg font-bold">{item.name}</h2>
                    <p className="text-xs text-(--sme-muted)">
                      Last checked {formatTimeAgo(item.last_checked_at)}
                    </p>
                  </div>
                  <span
                    className="rounded-md px-3 py-1.5 text-xs font-semibold"
                    data-tone="purple"
                  >
                    {Math.round((item.listings / total) * 100)}% of offers
                  </span>
                </div>
                <dl className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {[
                    ["Products", item.products],
                    ["Offers", item.listings],
                    ["In stock", item.available_listings],
                    ["With ratings", item.rated_listings],
                  ].map(([label, value]) => (
                    <div
                      className="rounded-lg bg-(--sme-soft) p-3"
                      key={label}
                    >
                      <dt className="text-[11px] text-(--sme-muted)">
                        {label}
                      </dt>
                      <dd className="mt-1 text-lg font-bold">
                        <CountUp value={value} />
                      </dd>
                    </div>
                  ))}
                </dl>
                <div className="mt-4">
                  <p className="mb-1.5 flex justify-between text-xs">
                    <span className="text-(--sme-muted)">
                      Offers in stock
                    </span>
                    <strong>{stockShare}%</strong>
                  </p>
                  <div
                    aria-hidden="true"
                    className="h-2 overflow-hidden rounded-full bg-(--sme-soft)"
                  >
                    <div
                      className="h-full rounded-full"
                      style={{
                        background: getMarketplaceColor(item.code, index),
                        width: `${stockShare}%`,
                      }}
                    />
                  </div>
                  <p className="mt-3 text-xs text-(--sme-muted)">
                    Average listed discount, in-stock offers:{" "}
                    <strong className="text-(--sme-ink)">
                      {item.average_discount_percentage === null
                        ? "—"
                        : `${formatNumber(
                            item.average_discount_percentage,
                            1,
                          )}%`}
                    </strong>
                  </p>
                </div>
                <div className="mt-5 flex flex-wrap gap-3">
                  <Link
                    className="sme-primary-button flex min-h-10 items-center gap-2 px-4 text-sm"
                    to={`/products?platform=${item.code}`}
                  >
                    Browse products
                    <SMEIcon className="size-4" name="arrowRight" />
                  </Link>
                  <a
                    className="sme-outline-button flex min-h-10 items-center gap-2 px-4 text-sm"
                    href={item.base_url}
                    rel="noopener noreferrer"
                    target="_blank"
                  >
                    Visit store
                    <SMEIcon className="size-4" name="external" />
                  </a>
                </div>
              </li>
            );
          })}
        </ul>
      </SMEContent>
    </>
  );
}
