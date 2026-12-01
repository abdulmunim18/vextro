import { useCallback, useState } from "react";
import { Link } from "react-router-dom";

import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { getReorderRecommendations } from "../services/smeDashboardService";
import { formatNumber } from "../utils/smeDashboard";
import {
  SMECard,
  SMEContent,
  SMEDialog,
  SMEProductImage,
} from "./SMEDashboardParts";

const MAXIMUM_LEAD_TIME = 365;

function ReorderDialog({ organizationId, productId, onClose }) {
  const [leadTime, setLeadTime] = useState("7");
  const [appliedLeadTime, setAppliedLeadTime] = useState(7);
  const [copyStatus, setCopyStatus] = useState("");
  const request = useSMERequest(
    useCallback(
      () =>
        getReorderRecommendations(organizationId, {
          lead_time_days: appliedLeadTime,
        }),
      [organizationId, appliedLeadTime],
    ),
  );
  const item = request.data?.items.find(
    ({ product }) => product.business_product_id === productId,
  );
  const leadTimeNumber = Number(leadTime);
  const isLeadTimeValid =
    leadTime !== "" &&
    Number.isInteger(leadTimeNumber) &&
    leadTimeNumber >= 0 &&
    leadTimeNumber <= MAXIMUM_LEAD_TIME;

  async function copyQuantity() {
    try {
      await navigator.clipboard.writeText(
        [
          item.product.name,
          item.product.sku ? `SKU ${item.product.sku}` : null,
          `Quantity ${item.suggested_order_quantity}`,
        ]
          .filter(Boolean)
          .join(", "),
      );
      setCopyStatus("Copied. Send it to your supplier to place the order.");
    } catch {
      setCopyStatus("Copying was blocked by your browser.");
    }
  }

  return (
    <SMEDialog onClose={onClose} title="Reorder suggestion">
      <form
        className="mb-5 flex items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (!isLeadTimeValid) return;
          setCopyStatus("");
          setAppliedLeadTime(leadTimeNumber);
        }}
      >
        <label className="flex-1 text-xs font-medium">
          Supplier lead time (days)
          <input
            className="sme-field mt-1"
            max={MAXIMUM_LEAD_TIME}
            min="0"
            onChange={(event) => setLeadTime(event.target.value)}
            required
            step="1"
            type="number"
            value={leadTime}
          />
        </label>
        <button
          className="sme-outline-button min-h-11 px-4 text-sm"
          disabled={!isLeadTimeValid || request.isLoading}
          type="submit"
        >
          Recalculate
        </button>
      </form>

      <SMEContent
        empty={`With a ${appliedLeadTime}-day lead time, this product does not need to be reordered now.`}
        isEmpty={Boolean(request.data) && !item}
        request={request}
      >
        {item ? (
          <>
            <div className="flex items-center gap-3">
              <SMEProductImage className="size-12" product={item.product} />
              <div className="min-w-0">
                <p className="font-semibold">{item.product.name}</p>
                <p className="text-xs text-(--sme-muted)">
                  {item.product.sku ? `SKU: ${item.product.sku}` : "No SKU"}
                </p>
              </div>
            </div>
            <div className="mt-4 rounded-lg p-4" data-tone="purple">
              <p className="text-xs">Suggested quantity</p>
              <p className="mt-1 text-2xl font-bold">
                {item.suggested_order_quantity === null
                  ? "Not available"
                  : `${formatNumber(item.suggested_order_quantity)} units`}
              </p>
            </div>
            <p className="mt-3 text-sm leading-6 text-(--sme-muted)">
              {item.reason}
            </p>
            <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
              {[
                ["Current stock", item.current_stock],
                ["Your reorder level", item.stored_reorder_level],
                ["Forecast, next 30 days", item.forecast_demand],
                ["Average daily sales", item.average_daily_demand],
                ["Safety stock (95%)", item.safety_stock],
                ["Reorder point", item.reorder_point],
                ["Target stock", item.recommended_stock],
                ["Days of stock left", item.days_of_cover],
              ].map(([label, value]) => (
                <div
                  className="flex justify-between gap-3 border-b border-(--sme-line) pb-2"
                  key={label}
                >
                  <dt className="text-(--sme-muted)">{label}</dt>
                  <dd className="font-semibold">{formatNumber(value, 1)}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-5 flex flex-wrap gap-3">
              <button
                className="sme-primary-button min-h-10 px-4 text-sm"
                disabled={!item.suggested_order_quantity}
                onClick={copyQuantity}
                type="button"
              >
                Copy order details
              </button>
              <Link
                className="sme-outline-button grid min-h-10 place-items-center px-4 text-sm"
                onClick={onClose}
                to="/sme/inventory#products"
              >
                Update stock
              </Link>
            </div>
            <p
              aria-live="polite"
              className="mt-3 min-h-5 text-xs text-(--sme-green)"
            >
              {copyStatus}
            </p>
          </>
        ) : null}
      </SMEContent>
      <p className="mt-2 text-xs leading-5 text-(--sme-muted)">
        VEXTRO does not place or record orders. Target stock covers the lead
        time plus 7 more days. Units already on order are not included.
      </p>
    </SMEDialog>
  );
}

export default function SMEReorderRecommendations({
  limit = null,
  revision = 0,
}) {
  const { organization } = useSMEWorkspace();
  const organizationId = organization.id;
  const [openProductId, setOpenProductId] = useState(null);
  const request = useSMERequest(
    useCallback(
      () => {
        // A new revision means the products changed, so load the list again.
        void revision;
        return getReorderRecommendations(organizationId, {});
      },
      [organizationId, revision],
    ),
  );
  const items = request.data?.items || [];
  const shownItems = limit ? items.slice(0, limit) : items;

  return (
    <SMECard
      action={
        limit ? (
          <Link className="sme-link text-xs" to="/sme/inventory">
            View all
          </Link>
        ) : (
          <span className="rounded px-2 py-1 text-xs" data-tone="neutral">
            {request.data ? `${items.length} products` : "Loading"}
          </span>
        )
      }
      id={limit ? undefined : "reorder"}
      info="Products at or below your reorder level, or the reorder point calculated from your sales for a 7-day lead time. Open Reorder to change the lead time. No order is placed."
      title="Reorder Recommendations"
    >
      <SMEContent
        empty="Nothing needs to be reordered right now."
        isEmpty={items.length === 0}
        request={request}
      >
        <ul
          className={
            limit
              ? "flex-1 divide-y divide-(--sme-line) border-t border-(--sme-line)"
              : "grid gap-3 lg:grid-cols-2"
          }
        >
          {shownItems.map((item) => (
            <li
              className={`flex items-center gap-3 ${
                limit
                  ? "py-3.5"
                  : "rounded-lg border border-(--sme-line) p-4"
              }`}
              key={item.product.business_product_id}
            >
              <SMEProductImage className="size-12" product={item.product} />
              <div className="min-w-0 flex-1">
                <p className="line-clamp-2 text-xs font-semibold leading-4">
                  {item.product.name}
                </p>
                <dl className="mt-2 flex gap-5 text-[10px]">
                  <div>
                    <dt className="text-(--sme-muted)">Forecast Demand</dt>
                    <dd className="mt-0.5 text-xs font-semibold">
                      {item.forecast_demand === null
                        ? "No sales data"
                        : `${formatNumber(item.forecast_demand)} units`}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-(--sme-muted)">Current Stock</dt>
                    <dd className="mt-0.5 text-xs font-semibold text-(--sme-red)">
                      {formatNumber(item.current_stock)} units
                    </dd>
                  </div>
                </dl>
              </div>
              <button
                aria-label={`Reorder ${item.product.name}`}
                className="sme-primary-button min-h-8 shrink-0 px-4 text-xs"
                onClick={() =>
                  setOpenProductId(item.product.business_product_id)
                }
                type="button"
              >
                Reorder
              </button>
            </li>
          ))}
        </ul>
      </SMEContent>
      {limit ? (
        <Link
          className="mt-4 grid min-h-9 place-items-center rounded-md border border-(--sme-accent-text) text-sm font-semibold text-(--sme-accent-text) hover:bg-(--sme-accent-soft)"
          to="/sme/inventory"
        >
          View All Recommendations
        </Link>
      ) : null}
      {openProductId !== null ? (
        <ReorderDialog
          onClose={() => setOpenProductId(null)}
          organizationId={organizationId}
          productId={openProductId}
        />
      ) : null}
    </SMECard>
  );
}
