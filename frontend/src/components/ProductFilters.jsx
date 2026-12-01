import { nestCategories } from "../utils/categories";
import { formatNumber } from "../utils/smeDashboard";
import MarketplaceMark from "./MarketplaceMark";
import SMEIcon from "./SMEIcon";

// The slider covers most products. The boxes under it accept any price.
const SLIDER_MAXIMUM = 500000;
const SLIDER_STEP = 5000;
const RATINGS = [4, 3, 2, 1];
const AVAILABILITY = [
  ["", "All"],
  ["available", "In Stock"],
  ["unavailable", "Out of Stock"],
];

function PriceRange({ minPrice, maxPrice, onChange }) {
  const clamp = (value, fallback) =>
    value === "" ? fallback : Math.min(SLIDER_MAXIMUM, Math.max(0, Number(value)));
  const low = clamp(minPrice, 0);
  const high = clamp(maxPrice, SLIDER_MAXIMUM);
  const start = Math.min(low, high);

  return (
    <fieldset>
      <legend className="text-[13px] font-semibold">Price Range (PKR)</legend>
      <div className="relative mt-4 h-4">
        <div className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-(--sme-line)" />
        <div
          className="absolute top-1/2 h-1 -translate-y-1/2 rounded-full bg-(--sme-accent)"
          style={{
            left: `${(start / SLIDER_MAXIMUM) * 100}%`,
            right: `${100 - (Math.max(low, high) / SLIDER_MAXIMUM) * 100}%`,
          }}
        />
        <input
          aria-label="Lowest price"
          aria-valuetext={`Rs. ${formatNumber(low)}`}
          // At the right end both handles overlap, and only this one can move.
          className={`sme-range ${low > SLIDER_MAXIMUM / 2 ? "z-10" : ""}`}
          max={SLIDER_MAXIMUM}
          min="0"
          onChange={(event) => {
            const value = Math.min(Number(event.target.value), high);
            onChange({ minPrice: value > 0 ? String(value) : "" });
          }}
          step={SLIDER_STEP}
          type="range"
          value={low}
        />
        <input
          aria-label="Highest price"
          aria-valuetext={
            high >= SLIDER_MAXIMUM ? "No limit" : `Rs. ${formatNumber(high)}`
          }
          className="sme-range"
          max={SLIDER_MAXIMUM}
          min="0"
          onChange={(event) => {
            const value = Math.max(Number(event.target.value), low);
            // The right end means no limit, not exactly this price.
            onChange({
              maxPrice: value < SLIDER_MAXIMUM ? String(value) : "",
            });
          }}
          step={SLIDER_STEP}
          type="range"
          value={high}
        />
      </div>
      <div className="mt-4 grid grid-cols-[1fr_auto_1fr] items-center gap-2">
        <input
          aria-label="Minimum price in rupees"
          className="sme-field !min-h-10 !px-2.5 !text-xs"
          min="0"
          onChange={(event) => onChange({ minPrice: event.target.value })}
          placeholder="Rs. 0"
          type="number"
          value={minPrice}
        />
        <span aria-hidden="true">–</span>
        <input
          aria-label="Maximum price in rupees"
          className="sme-field !min-h-10 !px-2.5 !text-xs"
          min="0"
          onChange={(event) => onChange({ maxPrice: event.target.value })}
          placeholder="No limit"
          type="number"
          value={maxPrice}
        />
      </div>
    </fieldset>
  );
}

export default function ProductFilters({
  draft,
  onChange,
  onApply,
  onClear,
  categories,
  brands,
  platforms,
  hasFilters,
  error,
}) {
  function togglePlatform(code) {
    onChange({
      platforms: draft.platforms.includes(code)
        ? draft.platforms.filter((item) => item !== code)
        : [...draft.platforms, code],
    });
  }

  return (
    <form
      className="sme-card grid gap-6 p-4"
      onSubmit={(event) => {
        event.preventDefault();
        onApply();
      }}
    >
      <header className="flex items-center justify-between gap-3">
        <h2 className="text-[15px] font-bold">Filters</h2>
        <button
          className="sme-link text-xs"
          disabled={!hasFilters}
          onClick={onClear}
          type="button"
        >
          Clear all
        </button>
      </header>

      <label className="text-[13px] font-semibold">
        Search
        <input
          className="sme-field mt-2 !min-h-10 font-normal"
          maxLength={200}
          onChange={(event) => onChange({ query: event.target.value })}
          placeholder="Product or model"
          type="search"
          value={draft.query}
        />
      </label>

      <label className="text-[13px] font-semibold">
        Category
        <select
          className="sme-field mt-2 !min-h-10 font-normal"
          onChange={(event) => onChange({ category: event.target.value })}
          value={draft.category}
        >
          <option value="">All Categories</option>
          {nestCategories(categories).map(({ category, nested }) => (
            <option key={category.id} value={category.slug}>
              {nested ? `– ${category.name}` : category.name}
            </option>
          ))}
        </select>
      </label>

      <PriceRange
        maxPrice={draft.maxPrice}
        minPrice={draft.minPrice}
        onChange={onChange}
      />

      <fieldset>
        <legend className="text-[13px] font-semibold">Platform</legend>
        <div className="mt-3 grid gap-3">
          {platforms.map((platform) => (
            <label
              className="flex cursor-pointer items-center gap-2.5 text-xs"
              key={platform.code}
            >
              <input
                checked={draft.platforms.includes(platform.code)}
                className="size-4"
                onChange={() => togglePlatform(platform.code)}
                type="checkbox"
              />
              <MarketplaceMark
                className="size-4"
                code={platform.code}
                name={platform.name}
              />
              {platform.name}
            </label>
          ))}
        </div>
        <p className="mt-2 text-[11px] text-(--sme-muted)">
          Leave all unticked to search every store.
        </p>
      </fieldset>

      <fieldset>
        <legend className="text-[13px] font-semibold">Rating</legend>
        <div className="mt-3 grid grid-cols-2 gap-2.5">
          {RATINGS.map((rating) => {
            const isActive = draft.rating === String(rating);

            return (
              <button
                aria-pressed={isActive}
                className={`sme-outline-button flex min-h-8 items-center justify-center gap-1.5 text-xs ${
                  isActive ? "!bg-(--sme-accent-soft)" : ""
                }`}
                key={rating}
                onClick={() =>
                  onChange({ rating: isActive ? "" : String(rating) })
                }
                type="button"
              >
                <SMEIcon
                  className={`size-3.5 ${isActive ? "" : "text-amber-500"}`}
                  isFilled
                  name="star"
                />
                {rating} & up
              </button>
            );
          })}
        </div>
      </fieldset>

      <fieldset>
        <legend className="text-[13px] font-semibold">Availability</legend>
        <div className="mt-3 grid gap-3">
          {AVAILABILITY.map(([value, label]) => (
            <label
              className="flex cursor-pointer items-center gap-2.5 text-xs"
              key={value || "all"}
            >
              <input
                checked={draft.availability === value}
                className="size-4"
                name="availability"
                onChange={() => onChange({ availability: value })}
                type="radio"
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>

      <label className="text-[13px] font-semibold">
        Brand
        <select
          className="sme-field mt-2 !min-h-10 font-normal"
          onChange={(event) => onChange({ brand: event.target.value })}
          value={draft.brand}
        >
          <option value="">All Brands</option>
          {brands.map((brand) => (
            <option key={brand.id} value={brand.slug}>
              {brand.name}
            </option>
          ))}
        </select>
      </label>

      <div>
        {error ? (
          <p className="mb-2 text-xs text-(--sme-red)" role="alert">
            {error}
          </p>
        ) : null}
        <button
          className="sme-primary-button min-h-10 w-full text-sm"
          disabled={Boolean(error)}
          type="submit"
        >
          Apply Filters
        </button>
      </div>
    </form>
  );
}
