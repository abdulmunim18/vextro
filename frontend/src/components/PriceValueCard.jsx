import { useEffect, useState } from "react";

import { getProductPriceInsights } from "../services/catalogService";
import { getApiErrorMessage } from "../utils/apiError";
import { formatPrice } from "../utils/productDisplay";

const FACTOR_LABELS = {
  price_versus_history: "against its history",
  distribution_rank: "days it was dearer",
  competitor_position: "against other shops",
  forecast_versus_current: "against the forecast",
  trend: "expected direction",
};

const ANOMALY_LABELS = {
  unusual_increase: "Unusual rise",
  sudden_discount_candidate: "Sudden drop",
};

function formatDay(value) {
  return new Intl.DateTimeFormat("en-PK", { dateStyle: "medium" }).format(
    new Date(`${value}T00:00:00Z`),
  );
}

function PriceValueCard({ productId }) {
  const [insights, setInsights] = useState(null);
  const [errorMessage, setErrorMessage] = useState("");

  useEffect(() => {
    let ignore = false;

    getProductPriceInsights(productId)
      .then((response) => {
        if (!ignore) {
          setInsights(response);
          setErrorMessage("");
        }
      })
      .catch((error) => {
        if (!ignore) {
          setInsights(null);
          setErrorMessage(
            getApiErrorMessage(error, "Offer comparison could not be loaded."),
          );
        }
      });

    return () => {
      ignore = true;
    };
  }, [productId]);

  const offers = insights?.offers || [];
  const anomalies = insights?.anomalies || [];
  const currency = insights?.currency || "PKR";

  return (
    <section
      id="best-value"
      className="mt-10 scroll-mt-32 rounded-3xl border border-vextro-border bg-white p-6 shadow-sm sm:p-9"
    >
      <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
        Best value
      </span>
      <h2 className="mt-3 text-3xl font-black tracking-tight text-vextro-ink">
        Which offer is priced best right now
      </h2>
      <p className="mt-3 max-w-2xl text-sm leading-7 text-vextro-muted">
        Each offer is scored from 0 to 100 against the same variant only: its
        price history, the other shops and, when published, the forecast.
      </p>

      {errorMessage ? (
        <p className="mt-6 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          {errorMessage}
        </p>
      ) : null}

      {insights && !offers.length ? (
        <p className="mt-6 rounded-2xl border border-dashed border-slate-300 bg-vextro-canvas p-5 text-sm leading-6 text-vextro-muted">
          {(insights.limitations || []).join(" ")}
        </p>
      ) : null}

      {offers.length ? (
        <ul className="mt-7 space-y-3">
          {offers.slice(0, 8).map((offer) => (
            <li
              key={offer.listing_id}
              className="flex flex-col gap-3 rounded-2xl border border-vextro-border p-4 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0">
                <p className="truncate text-sm font-black text-vextro-ink">
                  {offer.platform_name}
                  {offer.seller_name ? ` · ${offer.seller_name}` : ""}
                </p>
                <p className="mt-1 text-xs text-vextro-muted">
                  {[offer.variant_label, formatPrice(offer.current_price, currency)]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                <p className="mt-1 text-[11px] text-vextro-muted">
                  {Object.entries(offer.factors)
                    .map(([name, value]) => `${FACTOR_LABELS[name] || name} ${Math.round(value * 100)}`)
                    .join(" · ")}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-3">
                <div className="h-2 w-28 overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full bg-emerald-500"
                    style={{ width: `${offer.score}%` }}
                  />
                </div>
                <strong className="w-10 text-right text-lg font-black text-vextro-ink">
                  {Math.round(offer.score)}
                </strong>
              </div>
            </li>
          ))}
        </ul>
      ) : null}

      {anomalies.length ? (
        <div className="mt-7 rounded-2xl bg-amber-50 p-5">
          <span className="text-[10px] font-black uppercase tracking-wide text-amber-700">
            Unusual price moves (last 90 days)
          </span>
          <ul className="mt-2 space-y-1 text-xs leading-5 text-amber-900">
            {anomalies.map((anomaly) => (
              <li key={`${anomaly.product_variant_id}-${anomaly.observed_date}`}>
                • {formatDay(anomaly.observed_date)}:{" "}
                {anomaly.labels.map((label) => ANOMALY_LABELS[label]).find(Boolean) || "Unusual move"}{" "}
                of {Math.abs(Number(anomaly.percent_change)).toFixed(1)}% to{" "}
                {formatPrice(anomaly.price, currency)}
                {anomaly.variant_label ? ` (${anomaly.variant_label})` : ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {offers.length && insights.limitations?.length ? (
        <ul className="mt-5 space-y-1 text-xs leading-5 text-vextro-muted">
          {insights.limitations.map((limitation) => (
            <li key={limitation}>• {limitation}</li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

export default PriceValueCard;
