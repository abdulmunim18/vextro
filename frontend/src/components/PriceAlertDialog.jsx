import { useState } from "react";

import { useToast } from "../context/useToast";
import {
  createPriceAlert,
  updatePriceAlert,
} from "../services/priceAlertService";
import { formatRupees } from "../utils/consumerDisplay";
import { getSmeErrorMessage } from "../utils/smeError";
import ProductSearchBox from "./ProductSearchBox";
import { SMEDialog, SMEProductImage } from "./SMEDashboardParts";

const QUICK_DISCOUNTS = [5, 10, 15, 20];

// Creates a product alert, or changes the target of `alert`. `product` is
// { id, name, image_url, lowest_price }; without one the shopper picks it.
export default function PriceAlertDialog({
  product: initialProduct = null,
  alert = null,
  onClose,
  onSaved,
}) {
  const showToast = useToast();
  const [product, setProduct] = useState(initialProduct);
  const [target, setTarget] = useState(
    alert ? String(Number(alert.target_price)) : "",
  );
  const [isSaving, setIsSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  const currency = alert?.currency || "PKR";
  const currentPrice = Number(alert ? alert.current_price : product?.lowest_price);
  const targetPrice = Number(target);
  const isTargetValid = targetPrice > 0;
  const isAlreadyReached =
    isTargetValid && currentPrice > 0 && targetPrice >= currentPrice;

  async function handleSubmit(event) {
    event.preventDefault();
    setIsSaving(true);
    setErrorMessage("");

    try {
      if (alert) {
        await updatePriceAlert(alert.id, { target_price: targetPrice });
      } else {
        await createPriceAlert({
          canonical_product_id: product.id,
          target_price: targetPrice,
          currency,
        });
      }

      showToast(alert ? "Target price updated." : "Price alert created.");
      onSaved();
      onClose();
    } catch (error) {
      setErrorMessage(
        error.response?.status === 409 && !alert
          ? "You already have an active alert for this product. Change its target price instead."
          : getSmeErrorMessage(error, "The price alert was not saved."),
      );
      setIsSaving(false);
    }
  }

  return (
    <SMEDialog
      onClose={onClose}
      title={alert ? "Change target price" : "Create a price alert"}
    >
      {product ? (
        <div className="flex items-center gap-3 rounded-lg bg-(--sme-soft) p-3">
          <SMEProductImage className="size-12" product={product} />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold">{product.name}</p>
            <p className="text-xs text-(--sme-muted)">
              {currentPrice > 0
                ? `Lowest price now: ${formatRupees(currentPrice, currency)}`
                : "Out of stock right now"}
            </p>
          </div>
          {initialProduct || alert ? null : (
            <button
              className="sme-link text-xs"
              onClick={() => setProduct(null)}
              type="button"
            >
              Change
            </button>
          )}
        </div>
      ) : (
        <div className="min-h-72">
          <ProductSearchBox
            label="Find a product"
            onChoose={(item) =>
              setProduct({
                id: item.id,
                name: item.name,
                image_url: item.primary_image_url,
                lowest_price: item.lowest_price,
              })
            }
            placeholder="Find a product..."
          />
          <p className="mt-3 text-xs text-(--sme-muted)">
            Choose the product you want to watch.
          </p>
        </div>
      )}

      {product ? (
        <form className="mt-5 grid gap-4" onSubmit={handleSubmit}>
          <label className="text-sm font-medium">
            Target price ({currency})
            <input
              autoFocus
              className="sme-field mt-1.5"
              min="1"
              onChange={(event) => setTarget(event.target.value)}
              required
              step="any"
              type="number"
              value={target}
            />
          </label>
          {currentPrice > 0 ? (
            <div
              aria-label="Quick targets"
              className="flex flex-wrap gap-2"
              role="group"
            >
              {QUICK_DISCOUNTS.map((discount) => {
                const value = String(
                  Math.round((currentPrice * (100 - discount)) / 100),
                );

                return (
                  <button
                    aria-pressed={target === value}
                    className="sme-outline-button min-h-8 px-3 text-xs"
                    key={discount}
                    onClick={() => setTarget(value)}
                    type="button"
                  >
                    {discount}% lower
                  </button>
                );
              })}
            </div>
          ) : null}
          <p aria-live="polite" className="min-h-5 text-xs text-(--sme-muted)">
            {isAlreadyReached
              ? "The current price already meets this target. You will be notified the next time its price is checked."
              : isTargetValid && currentPrice > 0
                ? `You will be notified when the price falls ${formatRupees(
                    currentPrice - targetPrice,
                    currency,
                  )} (${Math.round(
                    ((currentPrice - targetPrice) / currentPrice) * 100,
                  )}%) or more.`
                : "You will be notified when the price reaches your target."}
          </p>
          {errorMessage ? (
            <p className="text-sm text-(--sme-red)" role="alert">
              {errorMessage}
            </p>
          ) : null}
          <button
            className="sme-primary-button min-h-11 text-sm"
            disabled={isSaving || !isTargetValid}
            type="submit"
          >
            {isSaving
              ? "Saving..."
              : alert
                ? "Save target price"
                : "Create alert"}
          </button>
        </form>
      ) : null}
    </SMEDialog>
  );
}
