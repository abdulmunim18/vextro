import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { getBrands, getCategories, getProductById } from "../services/catalogService";
import { nestCategories } from "../utils/categories";
import {
  eraseActivityHistory,
  getRecommendations,
} from "../services/recommendationService";
import { getApiErrorMessage } from "../utils/apiError";
import { formatPrice } from "../utils/productDisplay";

// What the API says the list is based on. Only the first two are personal.
const STRATEGY_LABELS = {
  behaviour: "Personalised from your activity",
  ratings: "Personalised from your ratings",
  context: "Matched to your filters, not personalised",
  popular: "Popular with other shoppers, not personalised yet",
  catalog: "Not personalised yet",
};

const emptyFilters = {
  search: "",
  category: "",
  brand: "",
  budgetMin: "",
  budgetMax: "",
  limit: "5",
};

function RecommendationsPage() {
  const [filters, setFilters] = useState(emptyFilters);
  const [categories, setCategories] = useState([]);
  const [brands, setBrands] = useState([]);
  const [result, setResult] = useState(null);
  const [products, setProducts] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState("");
  const [activityMessage, setActivityMessage] = useState("");

  useEffect(() => {
    let ignore = false;
    Promise.all([getCategories(), getBrands()])
      .then(([categoryData, brandData]) => {
        if (ignore) {
          return;
        }
        setCategories(Array.isArray(categoryData) ? categoryData : categoryData?.items || []);
        setBrands(Array.isArray(brandData) ? brandData : brandData?.items || []);
      })
      .catch(() => {
        if (!ignore) {
          setCategories([]);
          setBrands([]);
        }
      });
    return () => {
      ignore = true;
    };
  }, []);

  useEffect(() => {
    const timeoutId = window.setTimeout(() => {
      loadRecommendations(emptyFilters);
    }, 0);
    return () => window.clearTimeout(timeoutId);
  }, []);

  async function loadRecommendations(nextFilters) {
    setIsLoading(true);
    setErrorMessage("");
    try {
      const response = await getRecommendations({
        limit: Number(nextFilters.limit) || 5,
        search: nextFilters.search,
        budgetMin: nextFilters.budgetMin,
        budgetMax: nextFilters.budgetMax,
        categories: nextFilters.category ? [nextFilters.category] : [],
        brands: nextFilters.brand ? [nextFilters.brand] : [],
      });
      const details = await Promise.all(
        (response.product_ids || []).map(async (productId) => {
          try {
            const product = await getProductById(productId);
            return { id: productId, product };
          } catch {
            return { id: productId, product: null };
          }
        }),
      );
      setResult(response);
      setProducts(details);
    } catch (error) {
      setResult(null);
      setProducts([]);
      setErrorMessage(
        getApiErrorMessage(error, "Recommendations could not be loaded."),
      );
    } finally {
      setIsLoading(false);
    }
  }

  function handleSubmit(event) {
    event.preventDefault();
    loadRecommendations(filters);
  }

  function updateFilter(name, value) {
    setFilters((current) => ({ ...current, [name]: value }));
  }

  async function clearActivity() {
    const confirmed = window.confirm(
      "Delete the product views, comparisons, store clicks and searches recorded for your account? Saved products and price alerts are kept.",
    );
    if (!confirmed) {
      return;
    }
    setActivityMessage("");
    try {
      const { deleted } = await eraseActivityHistory();
      setActivityMessage(
        `Activity history cleared (${deleted} recorded ${deleted === 1 ? "action" : "actions"}).`,
      );
      await loadRecommendations(filters);
    } catch (error) {
      setActivityMessage(
        getApiErrorMessage(error, "Your activity history could not be cleared."),
      );
    }
  }

  return (
    <section className="bg-vextro-canvas py-14 sm:py-16">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
          For you
        </span>
        <h1 className="mt-3 text-4xl font-black tracking-tight text-vextro-ink sm:text-5xl">
          Recommendations
        </h1>
        <p className="mt-4 max-w-2xl text-sm leading-7 text-vextro-muted">
          Ranked from the VEXTRO catalog for the account you are signed in with.
          A category, brand, budget, or search gives the list a stated context.
        </p>

        <form
          className="mt-8 grid gap-4 rounded-3xl border border-vextro-border bg-white p-5 shadow-sm md:grid-cols-3"
          onSubmit={handleSubmit}
        >
          <label className="text-xs font-black uppercase tracking-wide text-vextro-muted">
            Search
            <input
              className="mt-2 w-full rounded-xl border border-vextro-border px-3 py-3 text-sm font-semibold text-vextro-ink"
              value={filters.search}
              onChange={(event) => updateFilter("search", event.target.value)}
            />
          </label>
          <label className="text-xs font-black uppercase tracking-wide text-vextro-muted">
            Category
            <select
              className="mt-2 w-full rounded-xl border border-vextro-border px-3 py-3 text-sm font-semibold text-vextro-ink"
              value={filters.category}
              onChange={(event) => updateFilter("category", event.target.value)}
            >
              <option value="">Any category</option>
              {nestCategories(categories).map(({ category, nested }) => (
                <option key={category.id || category.slug} value={category.name}>
                  {nested ? `– ${category.name}` : category.name}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-black uppercase tracking-wide text-vextro-muted">
            Brand
            <select
              className="mt-2 w-full rounded-xl border border-vextro-border px-3 py-3 text-sm font-semibold text-vextro-ink"
              value={filters.brand}
              onChange={(event) => updateFilter("brand", event.target.value)}
            >
              <option value="">Any brand</option>
              {brands.map((brand) => (
                <option key={brand.id || brand.slug} value={brand.name}>
                  {brand.name}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-black uppercase tracking-wide text-vextro-muted">
            Minimum budget
            <input
              className="mt-2 w-full rounded-xl border border-vextro-border px-3 py-3 text-sm font-semibold text-vextro-ink"
              inputMode="decimal"
              value={filters.budgetMin}
              onChange={(event) => updateFilter("budgetMin", event.target.value)}
            />
          </label>
          <label className="text-xs font-black uppercase tracking-wide text-vextro-muted">
            Maximum budget
            <input
              className="mt-2 w-full rounded-xl border border-vextro-border px-3 py-3 text-sm font-semibold text-vextro-ink"
              inputMode="decimal"
              value={filters.budgetMax}
              onChange={(event) => updateFilter("budgetMax", event.target.value)}
            />
          </label>
          <label className="text-xs font-black uppercase tracking-wide text-vextro-muted">
            How many
            <select
              className="mt-2 w-full rounded-xl border border-vextro-border px-3 py-3 text-sm font-semibold text-vextro-ink"
              value={filters.limit}
              onChange={(event) => updateFilter("limit", event.target.value)}
            >
              <option value="5">5</option>
              <option value="10">10</option>
              <option value="20">20</option>
            </select>
          </label>
          <div className="md:col-span-3">
            <button
              className="inline-flex min-h-11 items-center justify-center rounded-xl bg-vextro-primary px-6 text-sm font-black text-white"
              type="submit"
            >
              Update recommendations
            </button>
          </div>
        </form>

        {isLoading ? (
          <p className="mt-8 text-sm font-semibold text-vextro-muted">
            Ranking the catalog...
          </p>
        ) : null}
        {errorMessage ? (
          <p className="mt-8 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {errorMessage}
          </p>
        ) : null}
        {result?.reason ? (
          <div className="mt-8 rounded-2xl border border-vextro-border bg-white p-4">
            {STRATEGY_LABELS[result.strategy] ? (
              <span className="mb-2 inline-block rounded-full border border-vextro-border px-3 py-1 text-[11px] font-black uppercase tracking-wide text-vextro-primary">
                {STRATEGY_LABELS[result.strategy]}
              </span>
            ) : null}
            <p className="text-sm leading-6 text-vextro-ink">{result.reason}</p>
          </div>
        ) : null}
        <div className="mt-6 grid gap-4">
          {products.map((entry, index) => (
            <Link
              className="rounded-3xl border border-vextro-border bg-white p-5 shadow-sm transition hover:border-blue-200"
              key={entry.id}
              to={`/products/${entry.id}`}
            >
              <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                <div>
                  <span className="text-[10px] font-black uppercase tracking-wide text-vextro-muted">
                    Rank {index + 1}
                  </span>
                  <h2 className="mt-1 text-lg font-black text-vextro-ink">
                    {entry.product?.name || `Product #${entry.id}`}
                  </h2>
                </div>
                <div className="text-left sm:text-right">
                  <strong className="block text-sm font-black text-vextro-primary">
                    Score {Number(result?.scores?.[index] || 0).toFixed(3)}
                  </strong>
                  <span className="text-xs text-vextro-muted">
                    {entry.product?.lowest_price
                      ? formatPrice(entry.product.lowest_price, entry.product.currency || "PKR")
                      : "Open the product"}
                  </span>
                </div>
              </div>
            </Link>
          ))}
        </div>

        <div className="mt-8 rounded-2xl border border-vextro-border bg-white p-4">
          <p className="text-sm leading-6 text-vextro-muted">
            While you are signed in, the products you view, compare or open in a
            store, and your searches, are used to rank this list, together with
            saved products and price alerts.{" "}
            <Link className="font-bold text-vextro-primary" to="/privacy">
              Privacy notice
            </Link>
          </p>
          <button
            className="mt-3 inline-flex min-h-10 items-center justify-center rounded-xl border border-vextro-border bg-white px-4 text-sm font-black text-vextro-ink"
            type="button"
            onClick={clearActivity}
          >
            Clear my activity history
          </button>
          {activityMessage ? (
            <p className="mt-2 text-sm font-semibold text-vextro-ink" role="status">
              {activityMessage}
            </p>
          ) : null}
        </div>
      </div>
    </section>
  );
}

export default RecommendationsPage;
