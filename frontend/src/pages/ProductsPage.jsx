import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import CatalogSurface from "../components/CatalogSurface";
import CompareTray from "../components/CompareTray";
import ProductCard from "../components/ProductCard";
import ProductFilters from "../components/ProductFilters";
import { SMEContent } from "../components/SMEDashboardParts";
import SMEIcon from "../components/SMEIcon";
import { useActivityTracking } from "../context/useActivityTracking";
import { useSMERequest } from "../context/useSMERequest";
import { useToast } from "../context/useToast";
import { useWorkspacePreferences } from "../context/useWorkspacePreferences";
import {
  getBrands,
  getCategories,
  getPlatforms,
} from "../services/catalogService";
import { searchProducts } from "../services/consumerService";
import {
  readComparisonSelection,
  saveComparisonSelection,
} from "../utils/comparisonSelection";
import {
  NO_FILTERS,
  PAGE_SIZES,
  SORTS,
  buildProductQuery,
  getFilterError,
  readSearch,
  writeSearch,
} from "../utils/productFilters";
import { formatNumber, getPageNumbers } from "../utils/smeDashboard";

const LAYOUT_KEY = "vextro_product_layout";
const NO_PLATFORMS = [];

function toItems(response) {
  return Array.isArray(response) ? response : response?.items || [];
}

function FilterChips({ search, options, onRemove }) {
  const { filters } = search;
  const nameOf = (items, key, value) =>
    items.find((item) => item[key] === value)?.name || value;
  const chips = [
    filters.query && [`“${filters.query}”`, { query: "" }],
    filters.category && [
      nameOf(options.categories, "slug", filters.category),
      { category: "" },
    ],
    filters.brand && [
      nameOf(options.brands, "slug", filters.brand),
      { brand: "" },
    ],
    filters.minPrice && [
      `From Rs. ${formatNumber(filters.minPrice)}`,
      { minPrice: "" },
    ],
    filters.maxPrice && [
      `Up to Rs. ${formatNumber(filters.maxPrice)}`,
      { maxPrice: "" },
    ],
    ...filters.platforms.map((code) => [
      nameOf(options.platforms, "code", code),
      { platforms: filters.platforms.filter((item) => item !== code) },
    ]),
    filters.rating && [`${filters.rating} stars & up`, { rating: "" }],
    filters.availability && [
      filters.availability === "available" ? "In stock" : "Out of stock",
      { availability: "" },
    ],
  ].filter(Boolean);

  if (chips.length === 0) return null;

  return (
    <ul aria-label="Applied filters" className="mb-4 flex flex-wrap gap-2">
      {chips.map(([label, change]) => (
        <li key={label}>
          <button
            aria-label={`Remove filter: ${label}`}
            className="flex min-h-8 items-center gap-2 rounded-full px-3 text-xs font-medium transition hover:opacity-75"
            data-tone="purple"
            onClick={() => onRemove(change)}
            type="button"
          >
            {label}
            <SMEIcon className="size-3.5" name="close" />
          </button>
        </li>
      ))}
    </ul>
  );
}

function Pagination({ page, pageCount, pageSize, onPage, onPageSize }) {
  return (
    <footer className="mt-6 flex flex-wrap items-center justify-between gap-4">
      <nav aria-label="Product pages" className="flex flex-wrap gap-2">
        <button
          aria-label="Previous page"
          className="sme-outline-button grid size-9 place-items-center"
          disabled={page <= 1}
          onClick={() => onPage(page - 1)}
          type="button"
        >
          <SMEIcon className="size-4" name="chevronLeft" />
        </button>
        {getPageNumbers(page, pageCount).map((number, index) =>
          number === null ? (
            <span
              aria-hidden="true"
              className="grid size-9 place-items-center text-sm"
              key={`gap-${index}`}
            >
              ...
            </span>
          ) : (
            <button
              aria-current={number === page ? "page" : undefined}
              aria-label={`Page ${number}`}
              className={`grid h-9 min-w-9 place-items-center px-2 text-sm ${
                number === page ? "sme-primary-button" : "sme-outline-button"
              }`}
              key={number}
              onClick={() => onPage(number)}
              type="button"
            >
              {number}
            </button>
          ),
        )}
        <button
          aria-label="Next page"
          className="sme-outline-button grid size-9 place-items-center"
          disabled={page >= pageCount}
          onClick={() => onPage(page + 1)}
          type="button"
        >
          <SMEIcon className="size-4" name="chevronRight" />
        </button>
      </nav>
      <label className="flex items-center gap-3 text-sm">
        <span className="text-(--sme-muted)">Show:</span>
        <select
          className="sme-field !min-h-9 !w-36"
          onChange={(event) => onPageSize(Number(event.target.value))}
          value={pageSize}
        >
          {PAGE_SIZES.map((size) => (
            <option key={size} value={size}>
              {size} per page
            </option>
          ))}
        </select>
      </label>
    </footer>
  );
}

function Catalog({ search, onSearch, options }) {
  const showToast = useToast();
  const topBarPlatforms =
    useWorkspacePreferences()?.platforms ?? NO_PLATFORMS;
  const [draft, setDraft] = useState(search.filters);
  const [isFilterOpen, setIsFilterOpen] = useState(false);
  const [layout, setLayout] = useState(() =>
    localStorage.getItem(LAYOUT_KEY) === "list" ? "list" : "grid",
  );
  const [selected, setSelected] = useState(readComparisonSelection);

  useEffect(() => {
    saveComparisonSelection(selected);
  }, [selected]);

  const address = writeSearch(search).toString();
  const trackActivity = useActivityTracking();
  const searchedFor = search.filters.query;

  useEffect(() => {
    if (searchedFor) {
      trackActivity({ eventType: "search", searchQuery: searchedFor });
    }
  }, [searchedFor, trackActivity]);
  const request = useSMERequest(
    useCallback(
      () =>
        searchProducts(
          buildProductQuery(
            readSearch(new URLSearchParams(address)),
            topBarPlatforms,
          ),
        ),
      [address, topBarPlatforms],
    ),
  );
  const { items = [], total = 0, total_pages: pageCount = 1 } =
    request.data || {};
  const categoryNames = new Map(
    options.categories.map((category) => [category.id, category.name]),
  );
  const brandNames = new Map(
    options.brands.map((brand) => [brand.id, brand.name]),
  );
  const platformNames = new Map(
    options.platforms.map((platform) => [platform.code, platform.name]),
  );
  const hasFilters =
    writeSearch({ ...search, sort: "relevance", page: 1, pageSize: 24 }).size >
    0;

  function applyFilters(filters) {
    onSearch({ ...search, filters, page: 1 });
  }

  function chooseLayout(nextLayout) {
    localStorage.setItem(LAYOUT_KEY, nextLayout);
    setLayout(nextLayout);
  }

  function toggleCompare(product) {
    const isSelected = selected.some((item) => item.id === product.id);
    setSelected(
      isSelected
        ? selected.filter((item) => item.id !== product.id)
        : [...selected, { id: product.id, name: product.name }].slice(0, 3),
    );
    showToast(
      isSelected ? "Removed from comparison." : "Added to comparison.",
    );
  }

  return (
    <>
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[26px] font-bold leading-tight tracking-tight sm:text-[32px]">
            Product Search
          </h1>
          <p className="mt-1.5 text-sm text-(--sme-muted)">
            Search and discover products across Daraz, PriceOye and other
            stores.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <span aria-live="polite" className="text-sm text-(--sme-muted)">
            {request.data
              ? `${formatNumber(total)} ${total === 1 ? "result" : "results"} found`
              : ""}
          </span>
          <label className="sme-card flex min-h-11 items-center gap-2 !rounded-md px-3 text-sm">
            <span className="text-(--sme-muted)">Sort by:</span>
            <select
              className="bg-(--sme-card) py-2"
              onChange={(event) =>
                onSearch({ ...search, sort: event.target.value, page: 1 })
              }
              value={search.sort}
            >
              {Object.entries(SORTS).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <div aria-label="Layout" className="flex" role="group">
            {[
              ["grid", "Grid view"],
              ["list", "List view"],
            ].map(([key, label]) => (
              <button
                aria-label={label}
                aria-pressed={layout === key}
                className="sme-outline-button grid size-11 place-items-center"
                key={key}
                onClick={() => chooseLayout(key)}
                title={label}
                type="button"
              >
                <SMEIcon className="size-4.5" name={key} />
              </button>
            ))}
          </div>
          <button
            aria-expanded={isFilterOpen}
            className="sme-outline-button flex min-h-11 items-center gap-2 px-4 text-sm lg:hidden"
            onClick={() => setIsFilterOpen((current) => !current)}
            type="button"
          >
            <SMEIcon className="size-4" name="filter" />
            Filters
          </button>
        </div>
      </header>

      <div className="grid items-start gap-4 lg:grid-cols-[232px_minmax(0,1fr)]">
        <div className={isFilterOpen ? "" : "hidden lg:block"}>
          <ProductFilters
            brands={options.brands}
            categories={options.categories}
            draft={draft}
            error={getFilterError(draft)}
            hasFilters={hasFilters}
            onApply={() => applyFilters(draft)}
            onChange={(change) =>
              setDraft((current) => ({ ...current, ...change }))
            }
            onClear={() => applyFilters(NO_FILTERS)}
            platforms={options.platforms}
          />
        </div>

        <div className="min-w-0">
          <FilterChips
            onRemove={(change) =>
              applyFilters({ ...search.filters, ...change })
            }
            options={options}
            search={search}
          />
          <SMEContent
            empty={
              <div className="sme-card grid justify-items-center px-8 py-14">
                <SMEIcon
                  className="size-12 text-(--sme-accent-text)"
                  name="search"
                />
                <p className="mt-4">
                  No products match your search and filters.
                </p>
                {hasFilters ? (
                  <button
                    className="sme-primary-button mt-5 min-h-10 px-5 text-sm"
                    onClick={() => applyFilters(NO_FILTERS)}
                    type="button"
                  >
                    Clear all filters
                  </button>
                ) : null}
              </div>
            }
            isEmpty={items.length === 0}
            request={request}
          >
            <div
              className={
                layout === "list"
                  ? "grid gap-3"
                  : "grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4"
              }
            >
              {items.map((product, index) => {
                const isSelected = selected.some(
                  (item) => item.id === product.id,
                );

                return (
                  <ProductCard
                    compareDisabled={selected.length >= 3 && !isSelected}
                    index={index}
                    isSelected={isSelected}
                    key={product.id}
                    layout={layout}
                    onToggleCompare={toggleCompare}
                    platformNames={platformNames}
                    product={{
                      ...product,
                      brand_name: brandNames.get(product.brand_id),
                      category_name:
                        categoryNames.get(product.category_id) || "General",
                    }}
                  />
                );
              })}
            </div>
            <Pagination
              onPage={(page) => onSearch({ ...search, page })}
              onPageSize={(pageSize) =>
                onSearch({ ...search, page: 1, pageSize })
              }
              page={search.page}
              pageCount={pageCount}
              pageSize={search.pageSize}
            />
          </SMEContent>
          <CompareTray
            onClear={() => setSelected([])}
            onRemove={toggleCompare}
            products={selected}
          />
        </div>
      </div>
    </>
  );
}

export default function ProductsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const search = readSearch(searchParams);
  // Filter choices still work by their codes if these names do not load.
  const optionsRequest = useSMERequest(
    useCallback(
      () =>
        Promise.all([getCategories(), getBrands(), getPlatforms()]).then(
          ([categories, brands, platforms]) => ({
            categories: toItems(categories),
            brands: toItems(brands),
            platforms: toItems(platforms),
          }),
        ),
      [],
    ),
  );

  return (
    <CatalogSurface>
      <Catalog
        // New filters in the address, from a link or the back button, replace
        // the choices in the form.
        key={JSON.stringify(search.filters)}
        onSearch={(nextSearch) => setSearchParams(writeSearch(nextSearch))}
        options={
          optionsRequest.data || { categories: [], brands: [], platforms: [] }
        }
        search={search}
      />
    </CatalogSurface>
  );
}
