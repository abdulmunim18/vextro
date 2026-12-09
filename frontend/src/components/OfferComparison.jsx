import { useState } from "react";

import {
  formatCount,
  formatRating,
  formatRupees,
  getDiscount,
} from "../utils/consumerDisplay";
import { getMarketplaceDestination } from "../utils/marketplaceDestination";
import { formatWarranty } from "../utils/productDisplay";
import { formatTimeAgo } from "../utils/smeDashboard";
import MarketplaceMark from "./MarketplaceMark";
import { SellerTrustBadge, StoreTrustBadge } from "./MarketplaceListingCard";
import { SMEDialog, SMEInfo } from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";

const MAXIMUM_COMPARED = 4;
const DEFAULT_COMPARED = 3;

function StoreLink({ offer, className = "" }) {
  const destination = getMarketplaceDestination(
    offer.listing,
    offer.platform.name,
  );

  return (
    <a
      className={`sme-primary-button inline-flex min-h-8 items-center justify-center gap-1.5 whitespace-nowrap px-3 text-xs ${className}`}
      data-store-link
      href={destination.url}
      rel="noopener noreferrer"
      target="_blank"
    >
      {destination.isSearchFallback ? "Search Store" : "View Store"}
      <SMEIcon className="size-3.5" name="external" />
      <span className="sr-only">
        : {offer.platform.name}, {offer.seller}
      </span>
    </a>
  );
}

function Price({ listing }) {
  const discount = getDiscount(listing.current_price, listing.original_price);

  return (
    <>
      <strong className="whitespace-nowrap text-[15px]">
        {formatRupees(listing.current_price, listing.currency)}
      </strong>
      {discount ? (
        <span className="mt-1 flex items-center gap-2 whitespace-nowrap text-[11px]">
          <s className="text-(--sme-muted)">
            {formatRupees(listing.original_price, listing.currency)}
          </s>
          <span className="rounded px-1.5 py-0.5 font-medium" data-tone="green">
            {discount}% OFF
          </span>
        </span>
      ) : null}
    </>
  );
}

function Availability({ listing }) {
  return (
    <span
      className={`font-medium ${
        listing.is_available ? "text-(--sme-green)" : "text-(--sme-red)"
      }`}
    >
      {listing.is_available ? "In Stock" : "Out of Stock"}
    </span>
  );
}

function Rating({ listing }) {
  const rating = formatRating(listing.rating);

  return rating ? (
    <span>
      <span className="flex items-center gap-1.5 font-semibold">
        <SMEIcon className="size-4 text-amber-500" isFilled name="star" />
        {rating}
      </span>
      <span className="text-[11px] text-(--sme-muted)">
        ({formatCount(listing.review_count)}
        <span className="sr-only"> reviews</span>)
      </span>
    </span>
  ) : (
    <span className="text-(--sme-muted)">No ratings</span>
  );
}

function ConfirmTag({ missing }) {
  return missing ? (
    <span
      className="mt-1 inline-block rounded px-1.5 py-0.5 text-[11px] font-medium"
      data-tone="orange"
      title="The seller does not state this. The rest of the listing matches your choice."
    >
      Confirm {missing.join(" and ")} with seller
    </span>
  ) : null;
}

function ComparisonDialog({ offers, onClose }) {
  const prices = offers
    .filter((offer) => offer.listing.is_available)
    .map((offer) => Number(offer.listing.current_price));
  const lowest = Math.min(...prices);
  const rows = [
    ...(offers.some((offer) => offer.option)
      ? [
          [
            "Options",
            (offer) => (
              <>
                <span className="block">{offer.option}</span>
                <ConfirmTag missing={offer.missing} />
              </>
            ),
          ],
        ]
      : []),
    ["Price", (offer) => <Price listing={offer.listing} />],
    ["Availability", (offer) => <Availability listing={offer.listing} />],
    ["Seller", (offer) => offer.seller],
    ["Rating", (offer) => <Rating listing={offer.listing} />],
    ["Warranty", (offer) => formatWarranty(offer.listing)],
    ["Last checked", (offer) => formatTimeAgo(offer.listing.last_seen_at)],
    ["", (offer) => <StoreLink offer={offer} />],
  ];

  return (
    <SMEDialog isWide onClose={onClose} title="Compare selected offers">
      <div className="relative overflow-x-auto">
        <table className="w-full min-w-[520px] text-left text-xs">
          <thead>
            <tr>
              <td className="w-24" />
              {offers.map((offer) => {
                const isLowest =
                  offer.listing.is_available &&
                  Number(offer.listing.current_price) === lowest;

                return (
                  <th
                    className={`rounded-t-lg p-3 align-top ${
                      isLowest ? "bg-(--sme-green-soft)" : ""
                    }`}
                    key={offer.listing.id}
                    scope="col"
                  >
                    <span className="flex items-center gap-2 text-sm">
                      <MarketplaceMark
                        code={offer.platform.code}
                        name={offer.platform.name}
                      />
                      {offer.platform.name}
                    </span>
                    {isLowest ? (
                      <span className="mt-1 block text-[11px] text-(--sme-green)">
                        Lowest of these prices
                      </span>
                    ) : null}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody className="divide-y divide-(--sme-line)">
            {rows.map(([label, render]) => (
              <tr key={label || "store"}>
                <th
                  className="py-3 pr-3 align-top font-medium text-(--sme-muted)"
                  scope="row"
                >
                  {label || <span className="sr-only">Store link</span>}
                </th>
                {offers.map((offer) => (
                  <td className="p-3 align-top" key={offer.listing.id}>
                    {render(offer)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </SMEDialog>
  );
}

// Every offer for the chosen options. `listings` are in stock first, then by
// price. `unconfirmed` holds what the seller of a possible match leaves out.
export default function OfferComparison({
  listings,
  optionText,
  platforms,
  sellerTrust,
  storeTrust = {},
  priceRefresh,
  unconfirmed,
}) {
  const [showsAll, setShowsAll] = useState(true);
  const [storeId, setStoreId] = useState(null);
  const [isComparing, setIsComparing] = useState(true);
  const [chosenIds, setChosenIds] = useState(null);
  const [isDialogOpen, setIsDialogOpen] = useState(false);

  const offers = listings.map((listing) => {
    const platform = platforms.find(
      (item) => item.id === listing.platform_id,
    ) || { code: "", name: "Marketplace" };

    return {
      listing,
      platform,
      option: optionText.get(listing.id) || "",
      missing: unconfirmed.get(listing.id),
      // A store that sells the product itself names no separate seller.
      seller: listing.seller?.name || platform.name,
    };
  });
  // Each store once, in the order its first offer is listed.
  const stores = [
    ...new Set(listings.map((listing) => listing.platform_id)),
  ].map((id) => {
    const own = offers.filter((offer) => offer.listing.platform_id === id);

    return {
      id,
      platform: own[0].platform,
      count: own.length,
      // A confirmed match in stock comes before a cheaper possible one.
      best:
        own.find((offer) => offer.listing.is_available && !offer.missing) ||
        own[0],
    };
  });
  const bestOffers = stores.map((store) => store.best);
  const rows =
    storeId !== null
      ? offers.filter((offer) => offer.listing.platform_id === storeId)
      : showsAll
        ? offers
        : bestOffers;
  const inStockCount = offers.filter(
    (offer) => offer.listing.is_available,
  ).length;
  const unconfirmedCount = offers.filter((offer) => offer.missing).length;
  const defaultIds = bestOffers
    .filter((offer) => offer.listing.is_available)
    .slice(0, DEFAULT_COMPARED)
    .map((offer) => offer.listing.id);
  const selected = offers.filter((offer) =>
    (chosenIds ?? defaultIds).includes(offer.listing.id),
  );
  const selectedIds = selected.map((offer) => offer.listing.id);

  function toggle(id) {
    setChosenIds(
      selectedIds.includes(id)
        ? selectedIds.filter((item) => item !== id)
        : [...selectedIds, id],
    );
  }

  return (
    <section
      className="sme-card flex min-w-0 flex-col p-4"
      id="compare-prices"
    >
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <h2 className="text-[15px] font-bold">Compare Prices</h2>
          <SMEInfo text="Listings for the options you chose above: in stock first, then the lowest price. Sold-out listings show their last recorded price." />
          {priceRefresh === "idle" ? null : (
            <span
              aria-live="polite"
              className="text-[11px] text-(--sme-muted)"
            >
              {priceRefresh === "checking"
                ? "Checking latest prices..."
                : "Prices were just reloaded"}
            </span>
          )}
        </div>
        {offers.length > 1 ? (
          <div className="flex items-center gap-4 text-xs">
            <button
              aria-checked={isComparing}
              className="flex items-center gap-2"
              onClick={() => setIsComparing((current) => !current)}
              role="switch"
              type="button"
            >
              Compare
              <span
                aria-hidden="true"
                className={`flex h-5 w-9 items-center rounded-full p-0.5 transition ${
                  isComparing ? "bg-(--sme-accent)" : "bg-(--sme-line)"
                }`}
              >
                <span
                  className={`size-4 rounded-full bg-white shadow transition ${
                    isComparing ? "translate-x-4" : ""
                  }`}
                />
              </span>
            </button>
            {isComparing ? (
              <span
                aria-live="polite"
                className="border-l border-(--sme-line) pl-4 text-(--sme-muted)"
              >
                {selected.length}{" "}
                {selected.length === 1 ? "Offer" : "Offers"} Selected
              </span>
            ) : null}
          </div>
        ) : null}
      </header>

      {stores.length > 1 ? (
        <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
          <div
            aria-label="Filter listings by store"
            className="flex flex-wrap gap-2"
            role="group"
          >
            <button
              aria-pressed={storeId === null}
              className="sme-outline-button min-h-8 px-3"
              onClick={() => setStoreId(null)}
              type="button"
            >
              All stores ({offers.length})
            </button>
            {stores.map(({ id, platform, count }) => (
              <button
                aria-pressed={storeId === id}
                className="sme-outline-button flex min-h-8 items-center gap-2 px-3"
                key={id}
                onClick={() => setStoreId(storeId === id ? null : id)}
                type="button"
              >
                <MarketplaceMark
                  className="size-4"
                  code={platform.code}
                  name={platform.name}
                />
                {platform.name} ({count})
              </button>
            ))}
          </div>
          <span className="ml-auto text-(--sme-muted)">
            {inStockCount} in stock, {offers.length - inStockCount} out of
            stock
          </span>
        </div>
      ) : null}

      {offers.length === 0 ? (
        <p className="grid min-h-48 flex-1 place-items-center rounded-lg bg-(--sme-soft) p-6 text-center text-sm text-(--sme-muted)">
          No store lists the options you chose. Try another color or storage.
        </p>
      ) : (
        <div className="relative max-h-[36rem] overflow-auto rounded-lg border border-(--sme-line)">
          <table className="w-full min-w-[760px] text-xs">
            <thead className="sticky top-0 z-10 bg-(--sme-card)">
              <tr className="border-b border-(--sme-line) text-left">
                {[
                  "Platform",
                  "Price",
                  "Seller",
                  "Availability",
                  "Rating",
                  "Warranty",
                  "Actions",
                ].map((heading) => (
                  <th className="px-3 py-3.5 font-medium" key={heading}>
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-(--sme-line)">
              {rows.map((offer) => {
                const { listing, platform, seller } = offer;
                const isSelected = selectedIds.includes(listing.id);

                return (
                  <tr
                    className={`transition hover:bg-(--sme-soft) ${
                      isComparing && isSelected ? "bg-(--sme-accent-soft)" : ""
                    }`}
                    key={listing.id}
                  >
                    <td className="px-3 py-3.5">
                      <span className="flex items-center gap-3">
                        <MarketplaceMark
                          className="size-8"
                          code={platform.code}
                          name={platform.name}
                        />
                        <span className="font-medium">
                          {platform.name}
                          {offer.option ? (
                            <span className="mt-0.5 block text-[11px] font-normal text-(--sme-muted)">
                              {offer.option}
                            </span>
                          ) : null}
                          <ConfirmTag missing={offer.missing} />
                        </span>
                      </span>
                    </td>
                    <td className="px-3 py-3.5">
                      <Price listing={listing} />
                    </td>
                    <td className="px-3 py-3.5">
                      <span className="flex items-center gap-1.5 font-medium">
                        <span className="line-clamp-2">{seller}</span>
                        {listing.seller?.is_verified ? (
                          <span
                            className="shrink-0 text-(--sme-blue)"
                            title="The store marks this seller as verified"
                          >
                            <SMEIcon className="size-4" name="verified" />
                            <span className="sr-only">Verified seller</span>
                          </span>
                        ) : null}
                      </span>
                      {listing.seller_id === null ? (
                        <>
                          <span className="block text-[11px] text-(--sme-muted)">
                            Sold by the store
                          </span>
                          <span className="mt-1 inline-block">
                            <StoreTrustBadge
                              trust={storeTrust[String(platform.code).toLowerCase()]}
                            />
                          </span>
                        </>
                      ) : (
                        <span className="mt-1 inline-block">
                          <SellerTrustBadge
                            trust={sellerTrust[listing.seller_id]}
                          />
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-3.5">
                      <Availability listing={listing} />
                      <span className="mt-1 block whitespace-nowrap text-[11px] text-(--sme-muted)">
                        Checked {formatTimeAgo(listing.last_seen_at)}
                      </span>
                    </td>
                    <td className="px-3 py-3.5">
                      <Rating listing={listing} />
                    </td>
                    <td className="px-3 py-3.5 text-(--sme-muted)">
                      {formatWarranty(listing)}
                    </td>
                    <td className="px-3 py-3.5">
                      <StoreLink offer={offer} />
                      {isComparing && offers.length > 1 ? (
                        <label className="mt-2 flex cursor-pointer items-center gap-2">
                          <input
                            aria-label={`Compare ${platform.name}, ${
                              offer.option ? `${offer.option}, ` : ""
                            }${seller}, ${formatRupees(
                              listing.current_price,
                              listing.currency,
                            )}`}
                            checked={isSelected}
                            className="size-4"
                            disabled={
                              !isSelected &&
                              selected.length >= MAXIMUM_COMPARED
                            }
                            onChange={() => toggle(listing.id)}
                            type="checkbox"
                          />
                          Compare
                        </label>
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {unconfirmedCount > 0 ? (
        <p className="mt-3 rounded-md bg-(--sme-soft) px-4 py-3 text-xs leading-5">
          {unconfirmedCount}{" "}
          {unconfirmedCount === 1 ? "listing does" : "listings do"} not state
          everything you chose. Nothing {unconfirmedCount === 1 ? "it" : "they"}{" "}
          {unconfirmedCount === 1 ? "states" : "state"} differs from your
          choice, so confirm the rest with the seller before you buy.
        </p>
      ) : null}

      {storeId === null && offers.length > bestOffers.length ? (
        <button
          className="sme-link mt-3 flex items-center gap-1.5 self-start text-xs"
          onClick={() => setShowsAll((current) => !current)}
          type="button"
        >
          {showsAll
            ? "Show only the best offer of each store"
            : `Show all ${offers.length} listings`}
          <SMEIcon
            className={`size-4 transition ${showsAll ? "rotate-180" : ""}`}
            name="chevronDown"
          />
        </button>
      ) : null}

      <footer className="mt-auto flex flex-wrap items-center gap-4 pt-5">
        <p className="flex min-h-11 min-w-64 flex-1 items-center gap-3 rounded-md bg-(--sme-soft) px-4 text-xs text-(--sme-muted)">
          <SMEIcon
            className="size-5 shrink-0 text-(--sme-accent-text)"
            name="shield"
          />
          Prices are as listed by each store. Check the total, including
          delivery, before you buy.
        </p>
        {isComparing && offers.length > 1 ? (
          <button
            className="sme-outline-button flex min-h-11 items-center justify-center gap-3 !border-(--sme-accent-text) px-8 text-sm !font-semibold !text-(--sme-accent-text)"
            disabled={selected.length < 2}
            onClick={() => setIsDialogOpen(true)}
            title={
              selected.length < 2 ? "Select at least two offers" : undefined
            }
            type="button"
          >
            <SMEIcon name="scale" />
            Compare Selected ({selected.length})
          </button>
        ) : null}
      </footer>

      {isDialogOpen && selected.length > 1 ? (
        <ComparisonDialog
          offers={selected}
          onClose={() => setIsDialogOpen(false)}
        />
      ) : null}
    </section>
  );
}
