import { useState } from "react";
import { Link } from "react-router-dom";

import { formatRupees } from "../utils/consumerDisplay";
import { formatTimeAgo } from "../utils/smeDashboard";
import MarketplaceMark from "./MarketplaceMark";
import PriceAlertDialog from "./PriceAlertDialog";
import {
  SMEChange,
  SMEProductImage,
  SMESparkline,
} from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";
import WatchlistButton from "./WatchlistButton";

function getTrendColor(change) {
  const number = Number(change);
  if (!number) return "var(--sme-mark-blue)";
  return number < 0 ? "var(--sme-green)" : "var(--sme-red)";
}

export default function TrackedProductGrid({ items, onChanged }) {
  const [alertProduct, setAlertProduct] = useState(null);

  return (
    <>
      <ul className="grid gap-4 sm:grid-cols-2 2xl:grid-cols-3">
        {items.map((item, index) => {
          const { product } = item;

          return (
            <li
              className="sme-card sme-lift sme-rise flex flex-col p-4"
              key={product.id}
              style={{ animationDelay: `${Math.min(index, 8) * 40}ms` }}
            >
              <div className="flex gap-4">
                <SMEProductImage className="size-20" product={product} />
                <div className="min-w-0 flex-1">
                  <Link
                    className="line-clamp-2 text-sm font-semibold hover:text-(--sme-accent-text)"
                    to={`/products/${product.id}`}
                  >
                    {product.name}
                  </Link>
                  <p className="mt-1 text-xs text-(--sme-muted)">
                    {product.category_name}
                  </p>
                  <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] font-medium">
                    {item.is_watchlisted ? (
                      <span className="rounded px-2 py-0.5" data-tone="purple">
                        Watchlist
                      </span>
                    ) : null}
                    {item.active_alerts > 0 ? (
                      <span className="rounded px-2 py-0.5" data-tone="orange">
                        {item.active_alerts}{" "}
                        {item.active_alerts === 1 ? "alert" : "alerts"}
                      </span>
                    ) : null}
                  </div>
                </div>
                <WatchlistButton
                  className="!size-9 !min-h-0 shrink-0 !px-0"
                  productId={product.id}
                />
              </div>

              <div className="mt-4 flex items-end justify-between gap-3 border-t border-(--sme-line) pt-3">
                <div>
                  <p className="text-lg font-bold">
                    {item.lowest_price
                      ? formatRupees(item.lowest_price, item.currency)
                      : "Out of stock"}
                  </p>
                  {item.platform ? (
                    <p className="mt-1 flex items-center gap-1.5 text-xs text-(--sme-muted)">
                      <MarketplaceMark
                        className="size-4"
                        code={item.platform_code}
                        name={item.platform}
                      />
                      {item.platform}, {item.available_offers}{" "}
                      {item.available_offers === 1 ? "offer" : "offers"}
                    </p>
                  ) : null}
                </div>
                <SMESparkline
                  color={getTrendColor(item.change_percentage)}
                  label="Lowest price in the last 7 days"
                  points={item.trend}
                />
              </div>
              <div className="mt-2 flex min-h-5 items-center justify-between gap-3">
                <SMEChange
                  goodWhenDown
                  label="vs last 7 days"
                  value={item.change_percentage}
                />
                {item.last_checked_at ? (
                  <span className="text-[11px] text-(--sme-muted)">
                    Checked {formatTimeAgo(item.last_checked_at)}
                  </span>
                ) : null}
              </div>
              <div className="mt-auto grid grid-cols-2 gap-2 pt-4">
                <button
                  className="sme-outline-button flex min-h-9 items-center justify-center gap-2 text-xs"
                  onClick={() =>
                    setAlertProduct({
                      ...product,
                      lowest_price: item.lowest_price,
                    })
                  }
                  type="button"
                >
                  <SMEIcon className="size-4" name="bell" />
                  Set alert
                </button>
                <Link
                  className="sme-primary-button flex min-h-9 items-center justify-center gap-2 text-xs"
                  to={`/price-trends?product=${product.id}`}
                >
                  <SMEIcon className="size-4" name="trend" />
                  Price history
                </Link>
              </div>
            </li>
          );
        })}
      </ul>

      {alertProduct ? (
        <PriceAlertDialog
          onClose={() => setAlertProduct(null)}
          onSaved={onChanged}
          product={alertProduct}
        />
      ) : null}
    </>
  );
}
