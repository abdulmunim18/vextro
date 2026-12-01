import { useCallback, useState } from "react";
import { Link } from "react-router-dom";

import {
  SMEContent,
  SMEPageHeader,
} from "../components/SMEDashboardParts";
import SMEIcon from "../components/SMEIcon";
import TrackedProductGrid from "../components/TrackedProductGrid";
import { useSMERequest } from "../context/useSMERequest";
import { useWatchlist } from "../context/useWatchlist";
import { useWorkspacePreferences } from "../context/useWorkspacePreferences";
import { getTrackedProducts } from "../services/consumerService";

const SORTS = {
  newest: {
    label: "Recently added",
    compare: () => 0,
  },
  drop: {
    label: "Biggest price drop",
    compare: (first, second) =>
      Number(first.change_percentage ?? 0) -
      Number(second.change_percentage ?? 0),
  },
  low: {
    label: "Lowest price",
    compare: (first, second) =>
      Number(first.lowest_price ?? Infinity) -
      Number(second.lowest_price ?? Infinity),
  },
  high: {
    label: "Highest price",
    compare: (first, second) =>
      Number(second.lowest_price ?? 0) - Number(first.lowest_price ?? 0),
  },
};

// Shows every tracked product, or only the saved ones on the Watchlist page.
export default function TrackedProductsPage({ watchlistOnly = false }) {
  const { platforms } = useWorkspacePreferences();
  const { items: savedItems, isWatchlisted } = useWatchlist();
  const [sort, setSort] = useState("newest");
  const [search, setSearch] = useState("");
  // Saving or removing a product changes this, which loads the list again.
  const savedKey = savedItems.map((item) => item.id).join(",");
  const request = useSMERequest(
    useCallback(() => {
      void savedKey;
      return getTrackedProducts({ platforms });
    }, [platforms, savedKey]),
  );
  const allItems = (request.data?.items || []).filter(
    (item) => !watchlistOnly || isWatchlisted(item.product.id),
  );
  const term = search.trim().toLowerCase();
  const items = allItems
    .filter((item) => item.product.name.toLowerCase().includes(term))
    .sort(SORTS[sort].compare);

  return (
    <>
      <SMEPageHeader
        description={
          watchlistOnly
            ? "The products you saved, with today's lowest prices."
            : "Products in your watchlist and products with an active price alert."
        }
        title={watchlistOnly ? "Watchlist" : "Tracked Products"}
      />

      {allItems.length > 0 ? (
        <div className="mb-5 flex flex-wrap items-center gap-3">
          <label className="relative">
            <span className="sr-only">Find in this list</span>
            <span className="pointer-events-none absolute inset-y-0 left-3 grid place-items-center text-(--sme-muted)">
              <SMEIcon className="size-4" name="search" />
            </span>
            <input
              className="sme-field !w-64 !pl-9"
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Find in this list"
              type="search"
              value={search}
            />
          </label>
          <label className="flex items-center gap-2 text-sm">
            <span className="text-(--sme-muted)">Sort by:</span>
            <select
              className="sme-field !w-48"
              onChange={(event) => setSort(event.target.value)}
              value={sort}
            >
              {Object.entries(SORTS).map(([key, { label }]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <Link
            className="sme-primary-button ml-auto flex min-h-11 items-center gap-2 px-4 text-sm"
            to="/products"
          >
            <SMEIcon className="size-4.5" name="plus" />
            Track more products
          </Link>
        </div>
      ) : null}

      <SMEContent
        empty={
          <div className="sme-card grid justify-items-center px-8 py-12">
            <span
              className="grid size-16 place-items-center rounded-full"
              data-tone="purple"
            >
              <SMEIcon
                className="size-8"
                name={watchlistOnly ? "heart" : "bag"}
              />
            </span>
            <p className="mt-4 max-w-sm">
              {watchlistOnly
                ? "Your watchlist is empty. Press the heart on any product to save it."
                : "You are not tracking any products yet. Save one or set a price alert."}
            </p>
            <Link
              className="sme-primary-button mt-5 grid min-h-10 place-items-center px-5 text-sm"
              to="/products"
            >
              Find products
            </Link>
          </div>
        }
        isEmpty={allItems.length === 0}
        request={request}
      >
        {items.length > 0 ? (
          <TrackedProductGrid items={items} onChanged={request.reload} />
        ) : (
          <p className="py-12 text-center text-sm text-(--sme-muted)">
            Nothing here matches “{search.trim()}”.
          </p>
        )}
      </SMEContent>
    </>
  );
}
