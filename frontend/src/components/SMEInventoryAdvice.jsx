import { useCallback, useEffect, useState } from "react";

import { getBusinessProducts, getInventoryAdvice } from "../services/smeService";
import { getApiErrorMessage } from "../utils/apiError";

const STATUS_LABELS = {
  below_reorder_point: "Below reorder point",
  at_reorder_point: "At reorder point",
  above_reorder_point: "Above reorder point",
  unknown: "Unknown",
};

const METHOD_LABELS = {
  last_week: "Same weekday last week",
  moving_average: "28-day average",
  historical_mean: "All-time average",
  weekday_mean: "Weekday averages",
  exponential_smoothing: "Exponential smoothing",
  combined: "Combined averages",
  croston: "Croston (for slow movers)",
  calendar: "Ramadan, Eid and holiday calendar",
  holt_winters: "Holt-Winters weekly pattern",
  sarima: "SARIMA",
};

function accuracyGain(result) {
  if (result.confidence_scope !== "product_backtest") {
    return "Not measured";
  }
  return `${Math.round(Number(result.confidence) * 100)}%`;
}

function ForecastEvidence({ result }) {
  const backtest = result.backtest;
  const error = (name) => formatUnits(backtest?.metrics?.[name]?.mae);
  return (
    <div className="mt-4 rounded-2xl bg-slate-50 p-4 text-sm leading-6 text-slate-600">
      <p>
        <strong className="text-slate-950">Forecast method: </strong>
        {METHOD_LABELS[result.selected_model_name] || result.selected_model_name}
      </p>
      {backtest ? (
        <p>
          Tested on this product&apos;s newest {backtest.test_windows} periods of{" "}
          {backtest.horizon_days} days: average daily error{" "}
          {error(backtest.method)} units, against {error("last_week")} for last
          week&apos;s sales and {error("moving_average")} for the 28-day average.
        </p>
      ) : (
        <p>There is not enough sales history to measure accuracy yet.</p>
      )}
      {(result.preprocessing?.warnings || []).map((warning) => (
        <p className="font-semibold text-amber-600" key={warning}>
          {warning}
        </p>
      ))}
    </div>
  );
}

function formatUnits(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return "Not available";
  }
  return new Intl.NumberFormat("en-PK", {
    maximumFractionDigits: 2,
  }).format(number);
}

function SMEInventoryAdvice({
  organizationId,
  productsRevision = 0,
}) {
  const [products, setProducts] = useState([]);
  const [productId, setProductId] = useState("");
  const [leadTime, setLeadTime] = useState("7");
  const [serviceLevel, setServiceLevel] = useState("0.95");
  const [planningDays, setPlanningDays] = useState("7");
  const [onOrder, setOnOrder] = useState("0");
  const [horizon, setHorizon] = useState("30");
  const [result, setResult] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");

  const loadProducts = useCallback(async () => {
    setIsLoading(true);
    setError("");
    try {
      const data = await getBusinessProducts(organizationId, {
        page: 1,
        page_size: 100,
        is_active: true,
      });
      const items = Array.isArray(data?.items) ? data.items : [];
      setProducts(items);
      setProductId((current) => current || String(items[0]?.id || ""));
    } catch (requestError) {
      setError(getApiErrorMessage(requestError));
    } finally {
      setIsLoading(false);
    }
  }, [organizationId]);

  useEffect(() => {
    const timeoutId = window.setTimeout(loadProducts, 0);
    return () => window.clearTimeout(timeoutId);
  }, [loadProducts, productsRevision]);

  async function handleSubmit(event) {
    event.preventDefault();
    setIsSubmitting(true);
    setError("");
    try {
      const advice = await getInventoryAdvice(organizationId, Number(productId), {
        lead_time_days: Number(leadTime),
        service_level: Number(serviceLevel),
        planning_days: Number(planningDays),
        on_order: Number(onOrder),
        horizon_days: Number(horizon),
      });
      setResult(advice);
    } catch (requestError) {
      setResult(null);
      setError(getApiErrorMessage(requestError, "Inventory advice could not be calculated."));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <section
      id="inventory-advice"
      className="mt-8 scroll-mt-32 rounded-3xl border border-slate-200 bg-white p-7 shadow-sm sm:p-9"
    >
      <p className="text-xs font-black uppercase tracking-[0.18em] text-blue-600">
        Smart inventory
      </p>
      <h2 className="mt-3 text-3xl font-black tracking-tight text-slate-950">
        Reorder advice from this product&apos;s sales
      </h2>
      <p className="mt-4 max-w-3xl text-sm leading-7 text-slate-600">
        Stock comes from the product record. Lead time, service level, and units
        already on order are entered here because the catalog does not store them.
        The stored reorder level is not changed.
      </p>

      {isLoading ? (
        <p className="mt-6 text-sm font-semibold text-slate-500">Loading products...</p>
      ) : null}

      {!isLoading && products.length === 0 ? (
        <p className="mt-6 text-sm font-semibold text-slate-500">
          Add a business product before calculating stock advice.
        </p>
      ) : null}

      {products.length > 0 ? (
        <form className="mt-6 grid gap-4 md:grid-cols-3" onSubmit={handleSubmit}>
          <label className="text-xs font-black uppercase tracking-wide text-slate-500">
            Product
            <select
              className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-3 text-sm font-semibold text-slate-950"
              value={productId}
              onChange={(event) => setProductId(event.target.value)}
            >
              {products.map((product) => (
                <option key={product.id} value={product.id}>
                  {product.name}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-black uppercase tracking-wide text-slate-500">
            Lead time, days
            <input
              className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-3 text-sm font-semibold"
              value={leadTime}
              onChange={(event) => setLeadTime(event.target.value)}
            />
          </label>
          <label className="text-xs font-black uppercase tracking-wide text-slate-500">
            Service level
            <input
              className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-3 text-sm font-semibold"
              value={serviceLevel}
              onChange={(event) => setServiceLevel(event.target.value)}
            />
          </label>
          <label className="text-xs font-black uppercase tracking-wide text-slate-500">
            Planning days
            <input
              className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-3 text-sm font-semibold"
              value={planningDays}
              onChange={(event) => setPlanningDays(event.target.value)}
            />
          </label>
          <label className="text-xs font-black uppercase tracking-wide text-slate-500">
            Units on order
            <input
              className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-3 text-sm font-semibold"
              value={onOrder}
              onChange={(event) => setOnOrder(event.target.value)}
            />
          </label>
          <label className="text-xs font-black uppercase tracking-wide text-slate-500">
            Forecast days
            <select
              className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-3 text-sm font-semibold"
              value={horizon}
              onChange={(event) => setHorizon(event.target.value)}
            >
              <option value="7">7</option>
              <option value="14">14</option>
              <option value="30">30</option>
            </select>
          </label>
          <div className="md:col-span-3">
            <button
              className="inline-flex min-h-11 items-center justify-center rounded-xl bg-slate-950 px-6 text-sm font-black text-white"
              disabled={isSubmitting || !productId}
              type="submit"
            >
              {isSubmitting ? "Calculating..." : "Calculate advice"}
            </button>
          </div>
        </form>
      ) : null}

      {error ? (
        <p className="mt-6 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          {error}
        </p>
      ) : null}

      {result ? (
        <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[
            ["Expected units", formatUnits(result.expected_units)],
            ["Reorder point", formatUnits(result.reorder_point)],
            ["Safety stock", formatUnits(result.safety_stock)],
            ["Suggested order", formatUnits(result.recommended_order_quantity)],
            ["Current stock", formatUnits(result.current_stock)],
            ["Recommended stock", formatUnits(result.recommended_stock)],
            ["Status", STATUS_LABELS[result.stock_status] || result.stock_status],
            ["Error below last week", accuracyGain(result)],
          ].map(([label, value]) => (
            <div className="rounded-2xl bg-slate-50 p-4" key={label}>
              <span className="text-[10px] font-black uppercase tracking-wide text-slate-500">
                {label}
              </span>
              <strong className="mt-2 block text-lg font-black text-slate-950">
                {value}
              </strong>
            </div>
          ))}
        </div>
      ) : null}
      {result ? <ForecastEvidence result={result} /> : null}
    </section>
  );
}

export default SMEInventoryAdvice;
