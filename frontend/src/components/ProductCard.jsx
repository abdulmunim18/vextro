import { Link } from "react-router-dom";

import { useAuth } from "../context/useAuth";
import {
  formatCapacityLabel,
  formatCount,
  formatRating,
  formatRupees,
} from "../utils/consumerDisplay";
import { formatTimeAgo } from "../utils/smeDashboard";
import MarketplaceMark from "./MarketplaceMark";
import { SMEProductImage } from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";
import WatchlistButton from "./WatchlistButton";

const SHOWN_OFFERS = 3;

function SaveButton({ productId }) {
  const { isAuthenticated, hasRole } = useAuth();

  if (isAuthenticated && hasRole("consumer")) {
    return (
      <WatchlistButton
        className="!size-9 !min-h-0 !rounded-full !px-0"
        productId={productId}
      />
    );
  }

  // Other roles cannot have a watchlist, so only visitors get the link.
  if (isAuthenticated) return null;

  return (
    <Link
      aria-label="Log in to save to watchlist"
      className="grid size-9 place-items-center rounded-full border border-(--sme-line) bg-(--sme-card) text-(--sme-muted) hover:text-(--sme-accent-text)"
      title="Log in to save to watchlist"
      to="/login"
    >
      <SMEIcon className="size-4.5" name="heart" />
    </Link>
  );
}

function Rating({ product }) {
  const rating = formatRating(product.review_rating ?? product.highest_rating);

  if (!rating) {
    return <span className="text-(--sme-muted)">No ratings yet</span>;
  }

  return (
    <span className="flex items-center gap-1.5">
      <SMEIcon
        className="size-4 text-amber-500"
        isFilled
        name="star"
      />
      <strong className="font-semibold">{rating}</strong>
      {product.review_count > 0 ? (
        <span className="text-(--sme-muted)">
          ({formatCount(product.review_count)}
          <span className="sr-only"> reviews</span>)
        </span>
      ) : null}
    </span>
  );
}

function Offers({ offers, names }) {
  if (offers.length === 0) {
    return (
      <p className="py-1 text-xs text-(--sme-muted)">
        No store has this in stock right now.
      </p>
    );
  }

  return (
    <ul className="grid gap-2">
      {offers.slice(0, SHOWN_OFFERS).map((offer, index) => {
        const name = names.get(offer.platform_code) || offer.platform_code;

        return (
          <li
            className="flex items-center justify-between gap-3 text-xs"
            key={offer.platform_code}
          >
            <span className="flex min-w-0 items-center gap-2">
              <MarketplaceMark
                className="size-4"
                code={offer.platform_code}
                name={name}
              />
              <span className="truncate">{name}</span>
            </span>
            <strong
              className={`text-[13px] font-semibold ${
                index === 0 ? "text-(--sme-green)" : ""
              }`}
            >
              {formatRupees(offer.lowest_price)}
            </strong>
          </li>
        );
      })}
    </ul>
  );
}

export default function ProductCard({
  product,
  platformNames,
  layout = "grid",
  index = 0,
  isSelected = false,
  compareDisabled = false,
  onToggleCompare,
}) {
  const isList = layout === "list";
  const to = `/products/${product.id}`;
  const isAvailable = product.available_listing_count > 0;
  const offers = (product.marketplace_offers || [])
    .filter((offer) => offer.is_available && offer.lowest_price !== null)
    .sort(
      (first, second) =>
        Number(first.lowest_price) - Number(second.lowest_price),
    );
  const details =
    formatCapacityLabel(product.offer_ram_gb, product.offer_storage_gb) ||
    product.brand_name;

  return (
    <article
      className={`sme-card sme-lift sme-rise group relative ${
        isList
          ? "grid items-center gap-5 p-4 pr-16 sm:grid-cols-[8rem_minmax(0,1fr)_15rem]"
          : "flex h-full flex-col p-4"
      } ${isSelected ? "!border-(--sme-accent-text)" : ""}`}
      style={{ animationDelay: `${Math.min(index, 8) * 35}ms` }}
    >
      <Link
        aria-hidden="true"
        className={`grid place-items-center overflow-hidden ${
          isList ? "h-32" : "mb-4 h-40"
        }`}
        tabIndex={-1}
        to={to}
      >
        <SMEProductImage
          className={`transition duration-300 group-hover:scale-105 ${
            isList ? "size-28" : "size-36"
          }`}
          product={{ image_url: product.primary_image_url }}
        />
      </Link>

      <div className={isList ? "min-w-0" : ""}>
        <Link
          className="line-clamp-2 text-sm font-semibold leading-5 hover:text-(--sme-accent-text)"
          to={to}
        >
          {product.name}
        </Link>
        {details ? (
          <span
            className="mt-2 inline-block max-w-full truncate rounded px-2 py-0.5 text-[11px]"
            data-tone="neutral"
          >
            {details}
          </span>
        ) : null}
        {isList ? (
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
            <Rating product={product} />
            <span className="text-(--sme-muted)">{product.category_name}</span>
            {product.last_checked_at ? (
              <span className="text-(--sme-muted)">
                Checked {formatTimeAgo(product.last_checked_at)}
              </span>
            ) : null}
          </div>
        ) : null}
      </div>

      <div className={isList ? "" : "mt-3 flex flex-1 flex-col"}>
        <Offers names={platformNames} offers={offers} />
        <div
          className={`flex items-center justify-between gap-2 text-xs ${
            isList ? "mt-3" : "mt-auto pt-4"
          }`}
        >
          {isList ? null : <Rating product={product} />}
          <span
            className="rounded px-2 py-1 text-[11px] font-medium"
            data-tone={isAvailable ? "green" : "neutral"}
          >
            {isAvailable ? "In Stock" : "Out of Stock"}
          </span>
        </div>
        {isList ? null : (
          <div className="mt-3 flex items-center justify-between gap-2 border-t border-(--sme-line) pt-3 text-[11px] text-(--sme-muted)">
            <span title="When VEXTRO last saw this product on a store">
              {product.last_checked_at
                ? formatTimeAgo(product.last_checked_at)
                : ""}
            </span>
            <span
              className="truncate rounded px-2 py-1"
              data-tone="purple"
            >
              {product.category_name}
            </span>
          </div>
        )}
        <label
          className={`mt-3 flex min-h-9 items-center justify-center gap-2 rounded-md border text-xs font-medium transition ${
            isSelected
              ? "border-(--sme-accent-text) bg-(--sme-accent-soft) text-(--sme-accent-text)"
              : "border-(--sme-line) hover:border-(--sme-accent-text)"
          } ${compareDisabled ? "cursor-not-allowed opacity-50" : "cursor-pointer"}`}
          title={
            compareDisabled ? "You can compare up to 3 products" : undefined
          }
        >
          <input
            aria-label={`Compare ${product.name}`}
            checked={isSelected}
            className="size-4"
            disabled={compareDisabled}
            onChange={() => onToggleCompare(product)}
            type="checkbox"
          />
          Compare
        </label>
      </div>

      <div className="absolute right-3 top-3">
        <SaveButton productId={product.id} />
      </div>
    </article>
  );
}
