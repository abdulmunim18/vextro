import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  formatCompactPrice,
  formatDateTime,
  formatPrice,
  toFiniteNumber,
} from "../utils/productDisplay";

const MODEL_LABELS = {
  naive: "Last price (baseline)",
  moving_average: "7-day moving average",
  seasonal_naive: "Same day last week",
  drift: "Recent trend",
  exponential_smoothing: "Exponential smoothing",
  arima: "ARIMA",
  lstm: "LSTM",
  arima_lstm_ensemble: "ARIMA + LSTM",
};

function shortDay(date) {
  return new Intl.DateTimeFormat("en-PK", {
    month: "short",
    day: "numeric",
  }).format(date);
}

function buildForecastChart(history, forecast) {
  const rows = new Map();

  (history?.listings || []).forEach((listing) => {
    (listing.points || []).forEach((point) => {
      if (!point.is_available) {
        return;
      }

      const price = toFiniteNumber(point.price);
      const date = new Date(point.captured_at);

      if (price === null || Number.isNaN(date.getTime())) {
        return;
      }

      const key = date.toISOString().slice(0, 10);
      const existing = rows.get(key);

      rows.set(key, {
        key,
        timestamp: date.getTime(),
        label: shortDay(date),
        fullDate: formatDateTime(point.captured_at),
        historical:
          existing?.historical === undefined
            ? price
            : Math.min(existing.historical, price),
      });
    });
  });

  (forecast?.forecast || []).forEach((point) => {
    const price = toFiniteNumber(point.predicted_price);
    const date = new Date(`${point.forecast_date}T00:00:00Z`);

    if (price === null || Number.isNaN(date.getTime())) {
      return;
    }

    const key = point.forecast_date;
    const existing = rows.get(key) || {};
    const lower = toFiniteNumber(point.lower_price);
    const upper = toFiniteNumber(point.upper_price);

    rows.set(key, {
      ...existing,
      key,
      timestamp: date.getTime(),
      label: shortDay(date),
      fullDate: new Intl.DateTimeFormat("en-PK", {
        dateStyle: "medium",
      }).format(date),
      predicted: price,
      ...(lower !== null && upper !== null ? { range: [lower, upper] } : {}),
    });
  });

  const sorted = Array.from(rows.values()).sort(
    (first, second) => first.timestamp - second.timestamp,
  );
  const historyRows = sorted.filter((row) => row.predicted === undefined);
  const forecastRows = sorted.filter((row) => row.predicted !== undefined);
  const step = Math.max(1, Math.ceil(historyRows.length / 30));
  const sampledHistory = historyRows.filter(
    (row, index) => index % step === 0 || index === historyRows.length - 1,
  );

  return [...sampledHistory, ...forecastRows];
}

function againstLastPrice(relativeMae) {
  const ratio = toFiniteNumber(relativeMae);

  if (ratio === null) {
    return null;
  }

  const percent = Math.round(Math.abs(1 - ratio) * 100);

  if (percent === 0) {
    return "Same as last price";
  }

  return ratio < 1 ? `${percent}% less error` : `${percent}% more error`;
}

function Metric({ label, value, suffix = "" }) {
  return (
    <div className="rounded-xl bg-vextro-canvas p-3 text-center">
      <span className="block text-[9px] font-black uppercase tracking-wide text-vextro-muted">
        {label}
      </span>
      <strong className="mt-1 block text-xs font-black text-vextro-ink">
        {value ?? "Not reported"}
        {value !== null && value !== undefined ? suffix : ""}
      </strong>
    </div>
  );
}

function ModelComparison({ evaluation, selected, currency }) {
  const entries = Object.entries(evaluation?.test_metrics || {}).sort(
    ([, first], [, second]) => (first.mae ?? Infinity) - (second.mae ?? Infinity),
  );

  if (!entries.length) {
    return null;
  }

  return (
    <div className="mt-7 overflow-x-auto rounded-2xl border border-vextro-border">
      <table className="w-full min-w-[480px] text-left text-xs">
        <caption className="px-4 pt-4 text-left text-xs leading-5 text-vextro-muted">
          Every model was tested on {evaluation.test_days} recent days it had
          not seen. The chosen model was picked on earlier days, not on these.
        </caption>
        <thead>
          <tr className="text-[10px] font-black uppercase tracking-wide text-vextro-muted">
            <th className="px-4 py-3">Model</th>
            <th className="px-4 py-3">Average error (MAE)</th>
            <th className="px-4 py-3">WAPE</th>
            <th className="px-4 py-3">Against last price</th>
          </tr>
        </thead>
        <tbody>
          {entries.map(([name, score]) => (
            <tr
              key={name}
              className={`border-t border-vextro-border ${name === selected ? "bg-blue-50 font-black" : ""}`}
            >
              <td className="px-4 py-2 text-vextro-ink">
                {MODEL_LABELS[name] || name}
                {name === selected ? " · shown" : ""}
              </td>
              <td className="px-4 py-2">{formatPrice(score.mae, currency)}</td>
              <td className="px-4 py-2">{score.wape === null ? "–" : `${score.wape}%`}</td>
              <td className="px-4 py-2">
                {name === "naive" ? "Reference" : againstLastPrice(score.relative_mae) || "–"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PriceForecastCard({ history, forecast }) {
  const isAvailable = forecast?.status === "available";
  const currency = forecast?.currency || "PKR";
  const chartData = isAvailable
    ? buildForecastChart(history, forecast)
    : [];
  const firstPrediction = forecast?.forecast?.[0];
  const finalPrediction = forecast?.forecast?.at(-1);
  const evaluation = forecast?.evaluation || null;
  const modelLabel =
    evaluation?.model_label ||
    MODEL_LABELS[forecast?.model_name] ||
    forecast?.model_name;
  const hasRange = chartData.some((row) => row.range);

  return (
    <section
      id="price-forecast"
      className="mt-10 scroll-mt-32 rounded-3xl border border-vextro-border bg-white p-6 shadow-sm sm:p-9"
    >
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-start">
        <div>
          <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
            Price Forecast
          </span>
          <h2 className="mt-3 text-3xl font-black tracking-tight text-vextro-ink">
            Historical vs predicted price
          </h2>
          <p className="mt-3 max-w-2xl text-sm leading-7 text-vextro-muted">
            The green line is the stored daily price.
            {isAvailable
              ? ` The blue dashed line is the ${forecast.horizon_days}-day forecast.`
              : ""}
            {hasRange
              ? " The shaded band is where 80% of past errors would have put the price."
              : ""}
          </p>
        </div>

        {isAvailable ? (
          <div className="flex flex-wrap gap-2">
            {evaluation?.is_baseline ? (
              <span className="w-fit rounded-full bg-amber-50 px-4 py-2 text-xs font-black text-amber-800">
                Baseline: no model beat the last price
              </span>
            ) : null}
            <span className="w-fit rounded-full bg-blue-50 px-4 py-2 text-xs font-black capitalize text-vextro-primary">
              {forecast.confidence} confidence
            </span>
          </div>
        ) : null}
      </div>

      {!isAvailable ? (
        <div className="mt-7 rounded-2xl border border-dashed border-slate-300 bg-vextro-canvas p-7">
          <h3 className="text-lg font-black text-vextro-ink">
            Insufficient forecast data
          </h3>
          <ul className="mt-2 space-y-1 text-sm leading-6 text-vextro-muted">
            {(forecast?.limitations?.length
              ? forecast.limitations
              : ["A validated model output has not been published for this product."]
            ).map((limitation) => (
              <li key={limitation}>{limitation}</li>
            ))}
          </ul>
        </div>
      ) : (
        <>
          <div className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <Metric
              label="First prediction"
              value={formatPrice(firstPrediction?.predicted_price, currency)}
            />
            <Metric
              label="Final prediction"
              value={formatPrice(finalPrediction?.predicted_price, currency)}
            />
            <Metric
              label="Average error (MAE)"
              value={forecast.mae === null ? null : formatPrice(forecast.mae, currency)}
            />
            <Metric
              label="WAPE"
              value={forecast.wape ?? forecast.mape}
              suffix="%"
            />
            <Metric
              label="Against last price"
              value={againstLastPrice(forecast.relative_mae)}
            />
          </div>

          <div className="mt-8 h-[390px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={chartData} margin={{ top: 20, right: 20, bottom: 10, left: 10 }}>
                <CartesianGrid stroke="#e5eaf2" strokeDasharray="4 4" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: "#697386", fontSize: 11 }} tickLine={false} minTickGap={24} />
                <YAxis tick={{ fill: "#697386", fontSize: 11 }} tickLine={false} axisLine={false} width={65} tickFormatter={formatCompactPrice} domain={["auto", "auto"]} />
                <Tooltip
                  labelFormatter={(_, payload) => payload?.[0]?.payload?.fullDate || "Price point"}
                  formatter={(value, name) =>
                    Array.isArray(value)
                      ? [`${formatPrice(value[0], currency)} to ${formatPrice(value[1], currency)}`, name]
                      : [formatPrice(value, currency), name]
                  }
                  contentStyle={{ borderRadius: "16px", border: "1px solid #dfe5ef" }}
                />
                <Legend wrapperStyle={{ paddingTop: "18px", fontSize: "12px" }} />
                {hasRange ? (
                  <Area type="monotone" dataKey="range" name="80% range" stroke="none" fill="#3157d5" fillOpacity={0.12} connectNulls />
                ) : null}
                <Line type="monotone" dataKey="historical" name="Observed lowest price" stroke="#0fba83" strokeWidth={3} dot={{ r: 3 }} connectNulls />
                <Line type="monotone" dataKey="predicted" name={`Forecast: ${modelLabel}`} stroke="#3157d5" strokeWidth={3} strokeDasharray="8 5" dot={{ r: 3 }} connectNulls />
              </ComposedChart>
            </ResponsiveContainer>
          </div>

          <ModelComparison
            evaluation={evaluation}
            selected={forecast.model_name}
            currency={currency}
          />

          <div className="mt-7 grid gap-4 lg:grid-cols-2">
            <div className="rounded-2xl bg-vextro-canvas p-5">
              <span className="text-[10px] font-black uppercase tracking-wide text-vextro-muted">Model provenance</span>
              <p className="mt-2 text-sm font-black text-vextro-ink">
                {modelLabel} / {forecast.model_version}
              </p>
              <p className="mt-1 text-xs leading-5 text-vextro-muted">
                {forecast.training_observation_count} observations · {forecast.horizon_days}-day horizon · generated {formatDateTime(forecast.generated_at)}
              </p>
            </div>
            <div className="rounded-2xl bg-amber-50 p-5">
              <span className="text-[10px] font-black uppercase tracking-wide text-amber-700">Limitations</span>
              <ul className="mt-2 space-y-1 text-xs leading-5 text-amber-900">
                {(forecast.limitations || []).map((limitation) => (
                  <li key={limitation}>• {limitation}</li>
                ))}
                <li>• Forecasts are estimates, not guaranteed future prices.</li>
              </ul>
            </div>
          </div>
        </>
      )}
    </section>
  );
}

export default PriceForecastCard;
