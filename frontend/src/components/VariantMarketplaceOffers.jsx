import { useState } from "react";

import MarketplaceListingCard from "./MarketplaceListingCard";
import { getMarketplaceDestination } from "../utils/marketplaceDestination";

const REQUIRED_STORES = ["daraz", "priceoye", "shophive"];
// "All colors" can cover dozens of listings. The rest are one click away.
const SHOWN_LISTINGS = 4;

function normalizedCode(platform) {
  return String(platform?.code ?? platform?.name ?? "")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");
}

export default function VariantMarketplaceOffers({
  listings,
  platforms,
  platformNames,
  productName,
  selectedFields,
  showsMemory,
  sellerTrust,
  storeTrust = {},
  priceRefresh,
}) {
  const [expandedIds, setExpandedIds] = useState([]);
  const listingsByPlatform = new Map();
  for (const listing of listings) {
    if (!listingsByPlatform.has(listing.platform_id)) {
      listingsByPlatform.set(listing.platform_id, []);
    }
    listingsByPlatform.get(listing.platform_id).push(listing);
  }

  for (const platformListings of listingsByPlatform.values()) {
    platformListings.sort((first, second) =>
      Number(second.is_available) - Number(first.is_available) ||
      Number(first.current_price) - Number(second.current_price) ||
      first.id - second.id
    );
  }

  const requiredPlatforms = REQUIRED_STORES.map((code) =>
    platforms.find((platform) => normalizedCode(platform) === code) ?? {
      id: "missing-" + code,
      code,
      name: code === "priceoye"
        ? "PriceOye"
        : code[0].toUpperCase() + code.slice(1),
    }
  );
  const requiredIds = new Set(requiredPlatforms.map((platform) => platform.id));
  const additionalPlatforms = platforms.filter((platform) =>
    listingsByPlatform.has(platform.id) && !requiredIds.has(platform.id)
  );
  const visiblePlatforms = [...requiredPlatforms, ...additionalPlatforms];
  const availableListings = listings
    .filter((listing) => listing.is_available)
    .sort((first, second) =>
      Number(first.current_price) - Number(second.current_price)
    );
  const lowestListing = availableListings[0];

  return (
    <section id="marketplace-offers" className="mt-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
            Marketplace comparison
          </span>
          <h2 className="mt-2 text-3xl font-black tracking-tight text-vextro-ink">
            Offers for your selection
          </h2>
        </div>
        <span className="text-sm text-vextro-muted" aria-live="polite">
          {availableListings.length} in-stock {availableListings.length === 1 ? "offer" : "offers"}
        </span>
      </div>

      {priceRefresh !== "idle" && (
        <p className="mt-2 text-xs text-vextro-muted">
          {priceRefresh === "checking" ? "Checking latest prices…" : "Prices checked just now"}
        </p>
      )}

      <div className="mt-5 grid gap-5">
        {visiblePlatforms.map((platform) => {
          const platformListings = listingsByPlatform.get(platform.id) ?? [];
          const inStockCount = platformListings.filter(
            (listing) => listing.is_available
          ).length;
          const platformName =
            platform.name ?? platformNames.get(platform.id) ?? "Marketplace";
          const selectedSpecs = Object.entries(selectedFields ?? {})
            .filter(([key, value]) => key !== "condition" && value)
            .map(([, value]) => value);
          const searchTitle = [productName, ...selectedSpecs].join(" ");
          const searchDestination = getMarketplaceDestination(
            { title: searchTitle, product_url: "" },
            platformName,
          );

          return (
            <section
              className="overflow-hidden rounded-3xl border border-vextro-border bg-white shadow-sm"
              key={platform.id}
            >
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-vextro-border bg-slate-50 px-5 py-4 sm:px-7">
                <h3 className="text-xl font-black text-vextro-ink">
                  {platformName}
                </h3>
                <span className={"rounded-full px-3 py-1.5 text-xs font-black " + (
                  inStockCount > 0
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-slate-200 text-slate-600"
                )}>
                  {inStockCount > 0
                    ? inStockCount + " in stock"
                    : platformListings.length > 0
                      ? "Currently sold out"
                      : "Not available"}
                </span>
              </div>

              {platformListings.length > 0 ? (
                <div className="grid gap-4 p-4 sm:p-5">
                  {(expandedIds.includes(platform.id)
                    ? platformListings
                    : platformListings.slice(0, SHOWN_LISTINGS)
                  ).map((listing) => (
                    <MarketplaceListingCard
                      key={listing.id}
                      listing={listing}
                      platformName={platformName}
                      productName={productName}
                      isLowest={listing.id === lowestListing?.id}
                      sellerTrust={
                        listing.seller_id != null
                          ? sellerTrust[listing.seller_id] ?? null
                          : null
                      }
                      storeTrust={storeTrust?.[normalizedCode(platform)] ?? null}
                      showsMemory={showsMemory}
                    />
                  ))}
                  {platformListings.length > SHOWN_LISTINGS &&
                  !expandedIds.includes(platform.id) ? (
                    <button
                      className="inline-flex min-h-11 items-center justify-center rounded-xl border border-vextro-border bg-white px-5 text-sm font-black text-vextro-primary"
                      onClick={() =>
                        setExpandedIds((current) => [...current, platform.id])
                      }
                      type="button"
                    >
                      Show all {platformListings.length} {platformName}{" "}
                      listings
                    </button>
                  ) : null}
                </div>
              ) : (
                <div className="flex flex-col items-center px-6 py-10 text-center sm:px-8">
                  <p className="font-bold text-vextro-ink">
                    This item is not available on {platformName}.
                  </p>
                  <p className="mt-2 text-sm leading-6 text-vextro-muted">
                    {Object.keys(selectedFields ?? {}).length > 0
                      ? "This marketplace does not have the selected color and specifications."
                      : "VEXTRO has no listing of this product from this marketplace."}
                  </p>
                  <a
                    className="mt-5 inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-vextro-border bg-white px-5 text-sm font-black text-vextro-primary transition hover:border-emerald-300 hover:bg-emerald-50"
                    href={searchDestination.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Search on {platformName}
                    <span aria-hidden="true">↗</span>
                  </a>
                </div>
              )}
            </section>
          );
        })}
      </div>
    </section>
  );
}
