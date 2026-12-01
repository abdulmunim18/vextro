import { Link } from "react-router-dom";

import { comparisonPath } from "../utils/comparisonSelection";
import SMEIcon from "./SMEIcon";

// Products picked for comparison, kept in view at the bottom of the page.
export default function CompareTray({ products, onRemove, onClear }) {
  if (products.length === 0) return null;

  const path = comparisonPath(products);

  return (
    <aside
      aria-label="Products to compare"
      className="sme-card sme-rise sticky bottom-4 z-30 mt-6 flex flex-wrap items-center gap-3 p-3 shadow-xl"
    >
      <strong className="text-sm">
        Compare{" "}
        <span className="font-normal text-(--sme-muted)">
          {products.length}/3
        </span>
      </strong>
      <ul className="order-first flex min-w-0 basis-full gap-2 overflow-x-auto sm:order-none sm:flex-1 sm:flex-wrap">
        {products.map((product) => (
          <li
            className="flex max-w-56 shrink-0 items-center gap-2 rounded-md py-1 pl-3 pr-1 text-xs"
            data-tone="purple"
            key={product.id}
          >
            <span className="truncate">{product.name}</span>
            <button
              aria-label={`Remove ${product.name}`}
              className="grid size-6 shrink-0 place-items-center rounded hover:bg-(--sme-card)"
              onClick={() => onRemove(product)}
              type="button"
            >
              <SMEIcon className="size-3.5" name="close" />
            </button>
          </li>
        ))}
      </ul>
      <button
        className="sme-outline-button min-h-9 px-3 text-xs"
        onClick={onClear}
        type="button"
      >
        Clear
      </button>
      {path ? (
        <Link
          className="sme-primary-button flex min-h-9 flex-1 items-center justify-center gap-2 px-4 text-xs sm:flex-none"
          to={path}
        >
          <SMEIcon className="size-4" name="scale" />
          Compare {products.length} products
        </Link>
      ) : (
        <span className="px-2 text-xs text-(--sme-muted)">
          Choose one more product
        </span>
      )}
    </aside>
  );
}
