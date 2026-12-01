import { Link } from "react-router-dom";

import { useWatchlist } from "../context/useWatchlist";
import { formatPrice } from "../utils/productDisplay";

function SavedProduct({ item }) {
  const { toggle, pendingIds } = useWatchlist();
  const product = item.product;
  const pending = pendingIds.has(Number(product.id));

  return (
    <article className="flex min-w-0 flex-col rounded-2xl border border-vextro-border bg-white p-4 shadow-sm">
      <div className="flex gap-4">
        <Link
          className="grid size-20 shrink-0 place-items-center overflow-hidden rounded-2xl bg-slate-50"
          to={`/products/${product.id}`}
        >
          {product.primary_image_url ? (
            <img
              className="h-full w-full object-contain p-2"
              src={product.primary_image_url}
              alt={product.name}
              loading="lazy"
              referrerPolicy="no-referrer"
            />
          ) : (
            <span className="grid size-12 place-items-center rounded-xl bg-vextro-primary text-xl font-black text-white">
              {product.name.charAt(0).toUpperCase()}
            </span>
          )}
        </Link>
        <div className="min-w-0 flex-1">
          <Link
            className="line-clamp-2 text-sm font-black leading-5 text-vextro-ink hover:text-vextro-primary"
            to={`/products/${product.id}`}
          >
            {product.name}
          </Link>
          <p className="mt-1 truncate text-[11px] text-vextro-muted">
            {product.model || "Marketplace product"}
          </p>
          <strong className="mt-3 block text-sm font-black text-emerald-700">
            {product.lowest_price
              ? formatPrice(product.lowest_price, "PKR")
              : "No current offer"}
          </strong>
        </div>
      </div>
      <div className="mt-4 flex items-center justify-between gap-3 border-t border-vextro-border pt-3">
        <span className="truncate text-[10px] font-bold uppercase text-vextro-muted">
          {product.platform_codes?.join(" · ") || "Saved for later"}
        </span>
        <button
          className="shrink-0 text-xs font-black text-red-600 disabled:opacity-50"
          type="button"
          disabled={pending}
          onClick={() => toggle(product.id)}
        >
          {pending ? "Removing…" : "Remove"}
        </button>
      </div>
    </article>
  );
}

export default function WatchlistSection() {
  const { items, isLoading, errorMessage, reload } = useWatchlist();

  return (
    <section
      id="watchlist"
      className="mt-6 scroll-mt-24 rounded-2xl border border-vextro-border bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <span className="text-[10px] font-black uppercase tracking-[0.16em] text-vextro-primary">
            Saved for later
          </span>
          <h2 className="mt-1 text-xl font-black text-vextro-ink">Your Watchlist</h2>
        </div>
        <Link className="text-xs font-black text-vextro-primary" to="/products">
          + Add products
        </Link>
      </div>

      {errorMessage ? (
        <div className="mt-4 flex items-center justify-between gap-3 rounded-xl bg-red-50 p-4 text-xs font-bold text-red-700" role="alert">
          <span>{errorMessage}</span>
          <button type="button" className="font-black" onClick={reload}>Retry</button>
        </div>
      ) : null}

      {isLoading ? (
        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[0, 1, 2, 3].map((item) => (
            <div className="h-36 animate-pulse rounded-2xl bg-slate-100" key={item} />
          ))}
        </div>
      ) : items.length ? (
        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {items.slice(0, 8).map((item) => (
            <SavedProduct item={item} key={item.id} />
          ))}
        </div>
      ) : (
        <div className="mt-4 grid min-h-36 place-content-center justify-items-center rounded-2xl border border-dashed border-vextro-border bg-slate-50 p-5 text-center">
          <span className="text-3xl text-amber-500">☆</span>
          <h3 className="mt-2 text-sm font-black text-vextro-ink">Your watchlist is empty</h3>
          <p className="mt-1 text-xs text-vextro-muted">Use the star on any product to save it here.</p>
        </div>
      )}
    </section>
  );
}
