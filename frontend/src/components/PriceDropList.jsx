import { Link } from "react-router-dom";

import { formatRupees } from "../utils/consumerDisplay";
import { formatNumber, formatTimeAgo } from "../utils/smeDashboard";
import MarketplaceMark from "./MarketplaceMark";
import { SMEProductImage } from "./SMEDashboardParts";

export default function PriceDropList({ drops, className = "" }) {
  return (
    <ul className={className}>
      {drops.map((drop) => (
        <li key={drop.id}>
          <Link
            className="flex items-center gap-3 rounded-md px-1 py-3.5 hover:bg-(--sme-soft)"
            to={`/products/${drop.product.id}`}
          >
            <SMEProductImage className="size-16" product={drop.product} />
            <span className="min-w-0 flex-1">
              <span className="line-clamp-2 text-[13px] font-semibold leading-5">
                {drop.product.name}
              </span>
              <span className="mt-0.5 flex items-center gap-1.5 text-[11px] text-(--sme-muted)">
                <MarketplaceMark
                  className="size-3.5"
                  code={drop.platform_code}
                  name={drop.platform}
                />
                <span className="truncate">
                  {drop.platform}
                  {drop.offers > 1 ? `, ${drop.offers} offers` : ""}
                </span>
              </span>
              <strong className="mt-0.5 block text-[13px] text-(--sme-green)">
                {formatRupees(drop.new_price, drop.currency)}
              </strong>
              <span className="text-[11px] text-(--sme-muted)">
                was {formatRupees(drop.old_price, drop.currency)}
                {drop.is_current ? "" : ", changed or sold out since"}
              </span>
            </span>
            <span className="shrink-0 text-right">
              <span
                className="inline-block rounded-md px-2 py-1 text-xs font-semibold"
                data-tone="green"
              >
                <span aria-hidden="true">↓ </span>
                <span className="sr-only">Down </span>
                {formatNumber(drop.drop_percentage, 1)}%
              </span>
              <time
                className="mt-1.5 block text-[11px] text-(--sme-muted)"
                dateTime={drop.occurred_at}
              >
                {formatTimeAgo(drop.occurred_at)}
              </time>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
