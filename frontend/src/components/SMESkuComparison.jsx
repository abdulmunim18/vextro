import { Fragment, useState } from "react";
import { Link } from "react-router-dom";

import {
  RECOMMENDATIONS,
  SCORE_LABELS,
  formatMoney,
  formatNumber,
  formatSigned,
  getPageNumbers,
} from "../utils/smeDashboard";
import {
  SMEContent,
  SMEProductImage,
  SMEScoreRing,
} from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";

const ROWS_PER_PAGE = 5;
const SCORE_TEXT = {
  good: "text-(--sme-green)",
  below_average: "text-(--sme-orange)",
  poor: "text-(--sme-red)",
};
const NO_FILTERS = { recommendation: "", score: "", category: "" };

function getSuggestedPrice(item) {
  if (item.suggested_price_max === null) return "No price change suggested";
  const low = formatMoney(item.suggested_price_min, item.product.currency);
  const high = formatMoney(item.suggested_price_max, item.product.currency);
  return low === high ? low : `${low} to ${high}`;
}

function ItemDetails({ item, onAnalyze }) {
  return (
    <div className="grid gap-5 bg-(--sme-soft) p-4 text-xs lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      <div>
        <p className="leading-5">{item.reason}</p>
        <dl className="mt-3 grid gap-2">
          {[
            ["Suggested price", getSuggestedPrice(item)],
            [
              "Lowest competitor",
              formatMoney(item.lowest_competitor_price, item.product.currency),
            ],
            [
              "Your margin",
              item.margin_percentage === null
                ? "Add a cost price"
                : `${formatNumber(item.margin_percentage, 1)}%`,
            ],
          ].map(([label, value]) => (
            <div className="flex justify-between gap-4" key={label}>
              <dt className="text-(--sme-muted)">{label}</dt>
              <dd className="text-right font-semibold">{value}</dd>
            </div>
          ))}
        </dl>
        <div className="mt-4 flex flex-wrap gap-2">
          <button
            className="sme-primary-button min-h-8 px-3"
            onClick={() => onAnalyze(item.product.business_product_id)}
            type="button"
          >
            Test price scenarios
          </button>
          <Link
            className="sme-outline-button grid min-h-8 place-items-center px-3"
            to="/sme/inventory#products"
          >
            Edit price
          </Link>
        </div>
      </div>
      <ul className="divide-y divide-(--sme-line)">
        {item.competitors.map((competitor) => (
          <li
            className="flex items-center justify-between gap-4 py-2"
            key={competitor.watchlist_id}
          >
            <div className="min-w-0">
              <a
                className="line-clamp-1 font-semibold hover:underline"
                href={competitor.product_url}
                rel="noopener noreferrer"
                target="_blank"
              >
                {competitor.title}
              </a>
              <p className="text-(--sme-muted)">
                {[competitor.seller, competitor.platform]
                  .filter(Boolean)
                  .join(", ")}
              </p>
            </div>
            <div className="shrink-0 text-right">
              <p className="font-semibold">
                {formatMoney(competitor.price, competitor.currency)}
              </p>
              <p
                className={
                  competitor.is_available
                    ? "text-(--sme-green)"
                    : "text-(--sme-red)"
                }
              >
                {competitor.is_available ? "In stock" : "Out of stock"}
              </p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PageButton({ label, isCurrent, children, ...props }) {
  return (
    <button
      aria-current={isCurrent ? "page" : undefined}
      aria-label={label}
      className={`grid size-7 place-items-center text-xs ${
        isCurrent ? "sme-primary-button" : "sme-outline-button"
      }`}
      type="button"
      {...props}
    >
      {children}
    </button>
  );
}

export default function SMESkuComparison({
  request,
  selectedProductId,
  onSelect,
  onAnalyze,
  filters,
  onFiltersChange,
}) {
  const items = request.data?.items || [];
  const [search, setSearch] = useState("");
  const [areFiltersOpen, setAreFiltersOpen] = useState(false);
  const term = search.trim().toLowerCase();
  const visibleItems = items.filter(
    (item) =>
      (!term ||
        item.product.name.toLowerCase().includes(term) ||
        (item.product.sku || "").toLowerCase().includes(term)) &&
      (!filters.recommendation ||
        (filters.recommendation === "opportunity"
          ? ["increase", "decrease"].includes(item.recommendation)
          : item.recommendation === filters.recommendation)) &&
      (!filters.score || item.score_label === filters.score) &&
      (!filters.category ||
        String(item.product.category_id) === filters.category),
  );
  const pageCount = Math.max(
    1,
    Math.ceil(visibleItems.length / ROWS_PER_PAGE),
  );

  // A product opened from a link starts on its own page of the table.
  const [pageState, setPageState] = useState({ page: null });
  const selectedIndex = visibleItems.findIndex(
    (item) => item.product.business_product_id === selectedProductId,
  );
  const page = Math.min(
    pageCount,
    pageState.page ??
      (selectedIndex >= 0 ? Math.floor(selectedIndex / ROWS_PER_PAGE) + 1 : 1),
  );
  const firstIndex = (page - 1) * ROWS_PER_PAGE;
  const rows = visibleItems.slice(firstIndex, firstIndex + ROWS_PER_PAGE);
  const activeFilterCount = Object.values(filters).filter(Boolean).length;
  const categories = [
    ...new Map(
      items
        .filter((item) => item.product.category_id !== null)
        .map((item) => [item.product.category_id, item.product.category_name]),
    ),
  ];

  function goToPage(nextPage) {
    setPageState({ page: nextPage });
  }

  function changeFilter(key, value) {
    onFiltersChange({ ...filters, [key]: value });
    goToPage(1);
  }

  return (
    <section
      className="sme-card min-w-0 scroll-mt-28"
      id="sku-comparison"
    >
      <header className="flex flex-wrap items-center justify-between gap-3 p-4">
        <h2 className="flex items-center gap-3 text-[15px] font-bold">
          Competitor Watch – SKU Comparison
          <span
            className="rounded px-2 py-1 text-[11px] font-medium"
            data-tone="neutral"
          >
            {items.length} SKUs
          </span>
        </h2>
        <div className="flex flex-wrap gap-2.5">
          <button
            aria-expanded={areFiltersOpen}
            className="sme-outline-button flex min-h-8 items-center gap-2 px-3 text-xs"
            onClick={() => setAreFiltersOpen((current) => !current)}
            type="button"
          >
            <SMEIcon className="size-4" name="filter" />
            Filters{activeFilterCount ? ` (${activeFilterCount})` : ""}
          </button>
          <label className="relative">
            <span className="sr-only">Search SKU or Product</span>
            <span className="pointer-events-none absolute inset-y-0 left-3 grid place-items-center text-(--sme-muted)">
              <SMEIcon className="size-4" name="search" />
            </span>
            <input
              className="sme-field !min-h-8 !w-52 !pl-9 !text-xs"
              onChange={(event) => {
                setSearch(event.target.value);
                goToPage(1);
              }}
              placeholder="Search SKU or Product"
              type="search"
              value={search}
            />
          </label>
        </div>
      </header>

      {areFiltersOpen ? (
        <div className="flex flex-wrap items-end gap-3 border-t border-(--sme-line) p-4">
          {[
            [
              "recommendation",
              "Recommendation",
              [
                ["opportunity", "Pricing opportunities"],
                ...Object.entries(RECOMMENDATIONS).map(([value, { label }]) => [
                  value,
                  label,
                ]),
              ],
            ],
            ["score", "Score", Object.entries(SCORE_LABELS)],
            [
              "category",
              "Category",
              categories.map(([id, name]) => [String(id), name]),
            ],
          ].map(([key, label, options]) => (
            <label className="text-xs font-medium" key={key}>
              {label}
              <select
                className="sme-field mt-1 !min-h-9 !w-44 !text-xs"
                onChange={(event) => changeFilter(key, event.target.value)}
                value={filters[key]}
              >
                <option value="">All</option>
                {options.map(([value, name]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <button
            className="sme-outline-button min-h-9 px-3 text-xs"
            disabled={activeFilterCount === 0}
            onClick={() => {
              onFiltersChange(NO_FILTERS);
              goToPage(1);
            }}
            type="button"
          >
            Clear
          </button>
        </div>
      ) : null}

      <SMEContent
        empty={
          <>
            <p>No SKUs are being compared yet.</p>
            <Link
              className="sme-link mt-2 inline-block"
              to="/sme/competitors"
            >
              Monitor a competitor listing
            </Link>
          </>
        }
        isEmpty={items.length === 0}
        request={request}
      >
        <div className="relative overflow-x-auto">
          <table className="w-full min-w-[780px] text-xs">
            <thead>
              <tr className="border-y border-(--sme-line) bg-(--sme-soft) text-[11px]">
                <th className="py-3 pl-5 pr-2 text-left font-semibold">
                  SKU / Product
                </th>
                <th className="px-2 py-3 text-center font-semibold">
                  Your Price (PKR)
                </th>
                <th className="px-2 py-3 text-center font-semibold">
                  Market Avg. Price (PKR)
                </th>
                <th className="px-2 py-3 text-left font-semibold">Price Gap</th>
                <th className="px-2 py-3 text-left font-semibold">
                  Competitiveness Score
                </th>
                <th className="px-2 py-3 text-left font-semibold">
                  Recommendation
                </th>
                <th className="py-3 pl-2 pr-5">
                  <span className="sr-only">Details</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-(--sme-line)">
              {rows.map((item) => {
                const id = item.product.business_product_id;
                const isOpen = id === selectedProductId;
                const gap = Number(item.price_gap);
                const percentage = Number(item.price_gap_percentage);
                const recommendation = RECOMMENDATIONS[item.recommendation];

                return (
                  <Fragment key={id}>
                    <tr>
                      <td className="py-2.5 pl-5 pr-2">
                        <div className="flex items-center gap-4">
                          <SMEProductImage
                            className="size-11"
                            product={item.product}
                          />
                          <div>
                            <p className="line-clamp-2 max-w-44 font-semibold">
                              {item.product.name}
                            </p>
                            <p className="mt-1 text-[10px] text-(--sme-muted)">
                              {item.product.sku
                                ? `SKU: ${item.product.sku}`
                                : "No SKU"}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="px-2 text-center tabular-nums">
                        {formatNumber(item.own_price)}
                      </td>
                      <td className="px-2 text-center tabular-nums">
                        {formatNumber(item.market_average_price)}
                      </td>
                      <td className="px-2">
                        {item.price_gap === null ? (
                          "—"
                        ) : (
                          <>
                            <span
                              className={`block font-semibold ${
                                gap > 0
                                  ? "text-(--sme-red)"
                                  : "text-(--sme-green)"
                              }`}
                            >
                              {formatSigned(gap, 0)}
                            </span>
                            <span className="whitespace-nowrap text-[11px] text-(--sme-muted)">
                              {percentage === 0
                                ? "At average"
                                : `${formatNumber(Math.abs(percentage), 1)}% ${
                                    percentage > 0 ? "above" : "below"
                                  } avg.`}
                            </span>
                          </>
                        )}
                      </td>
                      <td className="px-2">
                        <span className="flex items-center gap-2.5">
                          <SMEScoreRing
                            label={item.score_label}
                            score={item.score}
                          />
                          <span className={SCORE_TEXT[item.score_label]}>
                            {SCORE_LABELS[item.score_label] || "No score"}
                          </span>
                        </span>
                      </td>
                      <td className="px-2">
                        <span
                          className="inline-block whitespace-nowrap rounded px-3 py-1.5 font-medium"
                          data-tone={recommendation.tone}
                        >
                          {recommendation.label}
                        </span>
                      </td>
                      <td className="pl-2 pr-5 text-right">
                        <button
                          aria-expanded={isOpen}
                          aria-label={`Details for ${item.product.name}`}
                          className="grid size-8 place-items-center rounded"
                          onClick={() => {
                            // Keep this page when the open row changes.
                            goToPage(page);
                            onSelect(isOpen ? null : id);
                          }}
                          type="button"
                        >
                          <SMEIcon
                            className={`size-4 transition ${
                              isOpen ? "rotate-180" : ""
                            }`}
                            name="chevronsDown"
                          />
                        </button>
                      </td>
                    </tr>
                    {isOpen ? (
                      <tr>
                        <td className="p-0" colSpan={7}>
                          <ItemDetails item={item} onAnalyze={onAnalyze} />
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
        {rows.length === 0 ? (
          <p className="p-8 text-center text-sm text-(--sme-muted)">
            No SKUs match your search and filters.
          </p>
        ) : null}
        <footer className="grid items-center gap-3 border-t border-(--sme-line) px-4 py-2.5 sm:grid-cols-[1fr_auto_1fr]">
          <p className="text-xs text-(--sme-muted)">
            {rows.length === 0
              ? "Showing 0 SKUs"
              : `Showing ${firstIndex + 1} to ${
                  firstIndex + rows.length
                } of ${visibleItems.length} SKUs`}
          </p>
          <nav aria-label="SKU pages" className="flex gap-1.5">
            <PageButton
              disabled={page === 1}
              label="Previous page"
              onClick={() => goToPage(page - 1)}
            >
              <SMEIcon className="size-3.5" name="chevronLeft" />
            </PageButton>
            {getPageNumbers(page, pageCount).map((number, index) =>
              number === null ? (
                <span
                  aria-hidden="true"
                  className="grid size-7 place-items-center text-xs"
                  key={`gap-${index}`}
                >
                  ...
                </span>
              ) : (
                <PageButton
                  isCurrent={number === page}
                  key={number}
                  label={`Page ${number}`}
                  onClick={() => goToPage(number)}
                >
                  {number}
                </PageButton>
              ),
            )}
            <PageButton
              disabled={page === pageCount}
              label="Next page"
              onClick={() => goToPage(page + 1)}
            >
              <SMEIcon className="size-3.5" name="chevronRight" />
            </PageButton>
          </nav>
        </footer>
      </SMEContent>
    </section>
  );
}
