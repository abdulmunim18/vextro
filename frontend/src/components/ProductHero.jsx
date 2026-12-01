import { useCallback, useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../context/useAuth";
import { useSMERequest } from "../context/useSMERequest";
import { useToast } from "../context/useToast";
import { getPriceTrend } from "../services/consumerService";
import {
  formatCount,
  formatRating,
  formatRupees,
  getDiscount,
} from "../utils/consumerDisplay";
import { buildRange, formatDay } from "../utils/smeDashboard";
import ConsumerPriceChart from "./ConsumerPriceChart";
import {
  SMEChange,
  SMEContent,
  SMEInfo,
  SMEProductImage,
} from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";
import VariantSelector from "./VariantSelector";
import WatchlistButton from "./WatchlistButton";

const HISTORY_DAYS = [7, 14, 30, 60, 90];

function Gallery({ images, name }) {
  const [chosenUrl, setChosenUrl] = useState("");
  const current =
    images.find((image) => image.image_url === chosenUrl) || images[0];

  return (
    <div className="min-w-0">
      <div className="grid h-64 place-items-center overflow-hidden">
        <SMEProductImage
          className="size-60 transition duration-300 hover:scale-110"
          label={name}
          product={{ image_url: current?.image_url }}
        />
      </div>
      {images.length > 1 ? (
        <ul className="mt-3 flex gap-2 overflow-x-auto pb-1">
          {images.map((image, index) => (
            <li key={image.image_url}>
              <button
                aria-label={`Show image ${index + 1} of ${images.length}`}
                aria-pressed={image === current}
                className="sme-outline-button grid size-12 place-items-center p-1"
                onClick={() => setChosenUrl(image.image_url)}
                type="button"
              >
                <SMEProductImage
                  className="size-10"
                  product={{ image_url: image.image_url }}
                />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function PriceHistory({ request, days, onDays }) {
  const trend = request.data;

  return (
    <div className="flex min-w-0 flex-col border-(--sme-line) p-5 max-xl:border-t xl:border-l">
      <header className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <h2 className="flex items-center gap-2 text-[15px] font-bold">
          Price History
          <span className="text-sm font-normal text-(--sme-muted)">
            ({days} Days)
          </span>
          <SMEInfo text="The lowest in-stock price at the end of each day, across all stores and options of this product. A gap is a day with no in-stock price on record." />
        </h2>
        <label>
          <span className="sr-only">History length</span>
          <select
            className="sme-field !min-h-8 !w-24 !px-2 !text-xs"
            onChange={(event) => onDays(Number(event.target.value))}
            value={days}
          >
            {HISTORY_DAYS.map((option) => (
              <option key={option} value={option}>
                {option} Days
              </option>
            ))}
          </select>
        </label>
      </header>
      <SMEContent request={request}>
        {trend ? (
          <>
            {/* Fills the card, however tall the options beside it are. */}
            <div className="relative min-h-56 flex-1">
              <div className="absolute inset-0">
                <ConsumerPriceChart className="h-full" trend={trend} />
              </div>
            </div>
            <div className="mt-4 flex flex-wrap justify-between gap-3 border-t border-(--sme-line) pt-4 text-[13px]">
              <span title={trend.lowest ? formatDay(trend.lowest.day) : ""}>
                Lowest Price:{" "}
                <strong className="font-semibold text-(--sme-green)">
                  {formatRupees(trend.lowest?.price, trend.currency)}
                </strong>
              </span>
              <span title={trend.highest ? formatDay(trend.highest.day) : ""}>
                Highest Price:{" "}
                <strong className="font-semibold text-(--sme-orange)">
                  {formatRupees(trend.highest?.price, trend.currency)}
                </strong>
              </span>
            </div>
            {trend.history_start ? (
              <p className="mt-2 text-[11px] text-(--sme-muted)">
                Recorded since{" "}
                {formatDay(trend.history_start, { year: "numeric" })}
              </p>
            ) : null}
          </>
        ) : null}
      </SMEContent>
    </div>
  );
}

// The card at the top of a product page. `selection` is what the chosen
// options cover, with the in-stock offers cheapest first.
export default function ProductHero({
  product,
  images,
  brandName,
  offerModel,
  selection,
  onChoicesChange,
}) {
  const { isAuthenticated, hasRole } = useAuth();
  const showToast = useToast();
  const [days, setDays] = useState(30);
  const request = useSMERequest(
    useCallback(() => {
      const range = buildRange(days);
      return getPriceTrend(product.id, {
        start_date: range.start,
        end_date: range.end,
      });
    }, [product.id, days]),
  );

  const { listings, offers, best } = selection;
  const bestOption = best ? offerModel.optionText.get(best.id) : "";
  // Set when no confirmed match is in stock.
  const missing = best ? selection.unconfirmed.get(best.id) : undefined;
  const storeCount = new Set(offers.map((offer) => offer.platform_id)).size;
  const rated = listings
    .filter((listing) => listing.rating !== null)
    .sort((first, second) => second.review_count - first.review_count)[0];
  const discount = best
    ? getDiscount(best.current_price, best.original_price)
    : null;
  const trend = request.data;
  // The weekly change is for the product's lowest price. It says nothing
  // about a dearer option.
  const showsChange =
    best &&
    trend?.current &&
    Number(trend.current.price) === Number(best.current_price);

  async function handleShare() {
    const link = {
      title: product.name,
      url: `${window.location.origin}/products/${product.id}`,
    };

    try {
      if (navigator.share) {
        await navigator.share(link);
      } else {
        await navigator.clipboard.writeText(link.url);
        showToast("Product link copied.");
      }
    } catch (error) {
      // Closing the share menu is not a failure.
      if (error.name !== "AbortError") {
        showToast("The link could not be shared.", { isError: true });
      }
    }
  }

  return (
    <section className="sme-card grid xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
      <div className="grid gap-6 p-5 md:grid-cols-[15rem_minmax(0,1fr)]">
        <Gallery images={images} name={product.name} />

        <div className="min-w-0">
          <p className="text-sm font-semibold text-(--sme-accent-text)">
            {brandName}
          </p>
          <h1 className="mt-1 flex flex-wrap items-center gap-3 text-2xl font-bold leading-tight sm:text-[28px]">
            {product.name}
            <span
              className="rounded px-2 py-1 text-xs font-medium"
              data-tone={missing ? "orange" : best ? "green" : "neutral"}
            >
              {missing
                ? "Check with seller"
                : best
                  ? "In Stock"
                  : "Out of Stock"}
            </span>
          </h1>
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px] text-(--sme-muted)">
            {rated ? (
              <span className="flex items-center gap-2">
                <SMEIcon
                  className="size-4.5 text-amber-500"
                  isFilled
                  name="star"
                />
                <strong className="text-(--sme-ink)">
                  {formatRating(rated.rating)}
                </strong>
                ({formatCount(rated.review_count)} reviews)
              </span>
            ) : (
              <span>No ratings yet</span>
            )}
            <span>
              {offers.length} {offers.length === 1 ? "offer" : "offers"} in
              stock
              {storeCount > 0
                ? ` on ${storeCount} ${storeCount === 1 ? "store" : "stores"}`
                : ""}
            </span>
          </div>

          <p className="mt-4 flex flex-wrap items-baseline gap-3 text-[26px] font-bold leading-tight">
            {best
              ? formatRupees(best.current_price, best.currency)
              : "No offer in stock"}
            {discount ? (
              <span className="flex items-baseline gap-2 text-xs font-medium">
                <s className="text-(--sme-muted)">
                  {formatRupees(best.original_price, best.currency)}
                </s>
                <span className="rounded px-2 py-1" data-tone="green">
                  {discount}% OFF
                </span>
              </span>
            ) : null}
          </p>
          {bestOption ? (
            <p className="mt-1 text-xs text-(--sme-muted)">
              Price for: {bestOption}
              {missing
                ? `. Confirm the ${missing.join(" and ")} with the seller.`
                : ""}
            </p>
          ) : null}
          <div className="mt-1.5 min-h-5">
            {showsChange ? (
              <SMEChange
                goodWhenDown
                label="vs 7 days ago"
                value={trend.week_change_percentage}
              />
            ) : null}
          </div>

          <p className="mt-2 text-[13px] leading-6 text-(--sme-muted)">
            {product.description ||
              `Compare ${product.name} prices, sellers, stock and warranty across stores, and check its price history before you buy.`}
          </p>

          <VariantSelector
            choices={selection.choices}
            model={offerModel}
            onSelect={onChoicesChange}
          />

          <div className="mt-5 flex flex-wrap gap-3">
            {isAuthenticated && hasRole("consumer") ? (
              <WatchlistButton
                className="!border-(--sme-accent-text) !text-(--sme-accent-text)"
                productId={product.id}
                showLabel
              />
            ) : isAuthenticated ? null : (
              <Link
                className="sme-outline-button flex min-h-10 items-center gap-2 px-4 text-sm"
                to="/login"
              >
                <SMEIcon className="size-4.5" name="heart" />
                Log in to save
              </Link>
            )}
            <button
              className="sme-outline-button flex min-h-10 items-center gap-2 px-5 text-sm"
              onClick={handleShare}
              type="button"
            >
              <SMEIcon
                className="size-4.5 text-(--sme-accent-text)"
                name="share"
              />
              Share
            </button>
          </div>
        </div>
      </div>

      <PriceHistory days={days} onDays={setDays} request={request} />
    </section>
  );
}
