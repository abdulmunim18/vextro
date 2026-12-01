import { useCallback, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Link } from "react-router-dom";

import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { getDemandForecast } from "../services/smeDashboardService";
import { formatDay, formatNumber } from "../utils/smeDashboard";
import { SMECard, SMEChange, SMEContent } from "./SMEDashboardParts";

const HORIZONS = [7, 14, 30, 60, 90];
const AXIS_TICK = { fill: "var(--sme-muted)", fontSize: 11 };

function ForecastTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const { day, units } = payload[0].payload;

  return (
    <div className="sme-card px-3 py-2 text-xs shadow-lg">
      <p className="text-(--sme-muted)">{formatDay(day, { year: "numeric" })}</p>
      <p className="mt-1 font-semibold">{formatNumber(units, 1)} units</p>
    </div>
  );
}

export default function SMEDemandForecast({
  chartClassName = "h-52",
  initialCategoryId = "",
}) {
  const { organization } = useSMEWorkspace();
  const organizationId = organization.id;
  const [horizon, setHorizon] = useState(30);
  const [categoryId, setCategoryId] = useState(initialCategoryId);
  const [unavailableHorizon, setUnavailableHorizon] = useState(null);

  const request = useSMERequest(
    useCallback(
      () =>
        getDemandForecast(organizationId, {
          horizon_days: horizon,
          category_id: categoryId,
        }),
      [organizationId, horizon, categoryId],
    ),
  );
  const forecast = request.data;
  const shownHorizon = forecast?.horizon_days ?? horizon;
  const points = (forecast?.points || []).map((point) => ({
    day: point.day,
    units: Number(point.units),
  }));

  return (
    <SMECard
      action={
        <label>
          <span className="sr-only">Forecast category</span>
          <select
            className="sme-field !min-h-8 !w-28 !px-1.5 !text-xs"
            onChange={(event) => setCategoryId(event.target.value)}
            value={categoryId}
          >
            <option value="">All Categories</option>
            {(forecast?.categories || []).map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </select>
        </label>
      }
      info={
        forecast?.method_note ||
        "An estimate from the sales you have imported."
      }
      subtitle={`(Next ${shownHorizon} Days)`}
      title="Demand Forecast"
    >
      <SMEContent
        empty={
          <>
            <p>Import sales from at least two different days to see a forecast.</p>
            <Link
              className="sme-link mt-2 inline-block"
              to="/sme/integrations#sales-import"
            >
              Import sales
            </Link>
          </>
        }
        isEmpty={forecast?.total_units === null}
        request={request}
      >
        <p className="text-xs text-(--sme-muted)">Total Forecasted Demand</p>
        <p className="mt-1 text-xl font-bold">
          {formatNumber(forecast?.total_units)}
          <span className="ml-2 text-xs font-normal text-(--sme-muted)">
            units
          </span>
        </p>
        <div className="mt-1 min-h-5">
          {forecast?.change_percentage === null ? (
            <span className="text-xs text-(--sme-muted)">
              Needs {shownHorizon} days of sales to show a change
            </span>
          ) : (
            <SMEChange
              label={`vs ${shownHorizon} days of sales to ${formatDay(
                forecast?.history_end,
              )}`}
              value={forecast?.change_percentage}
            />
          )}
        </div>
        <div className={`mt-3 ${chartClassName}`}>
          <ResponsiveContainer height="100%" width="100%">
            <AreaChart
              data={points}
              margin={{ top: 8, right: 10, bottom: 0, left: -18 }}
            >
              <defs>
                <linearGradient id="sme-forecast-fill" x1="0" x2="0" y1="0" y2="1">
                  <stop
                    offset="0%"
                    stopColor="var(--sme-accent-text)"
                    stopOpacity={0.2}
                  />
                  <stop
                    offset="100%"
                    stopColor="var(--sme-accent-text)"
                    stopOpacity={0.03}
                  />
                </linearGradient>
              </defs>
              <CartesianGrid
                stroke="var(--sme-line)"
                strokeDasharray="3 3"
                vertical={false}
              />
              <XAxis
                axisLine={false}
                dataKey="day"
                minTickGap={28}
                tick={AXIS_TICK}
                tickFormatter={(value) => formatDay(value)}
                tickLine={false}
              />
              <YAxis
                axisLine={false}
                tick={AXIS_TICK}
                tickFormatter={(value) => formatNumber(value, 1)}
                tickLine={false}
              />
              <Tooltip content={<ForecastTooltip />} />
              <Area
                activeDot={{ r: 5, stroke: "var(--sme-card)", strokeWidth: 2 }}
                dataKey="units"
                dot={{ r: 1.5, fill: "var(--sme-accent-text)", strokeWidth: 0 }}
                fill="url(#sme-forecast-fill)"
                isAnimationActive={false}
                stroke="var(--sme-accent-text)"
                strokeWidth={2}
                type="linear"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </SMEContent>

      <div
        aria-label="Forecast length"
        className="mt-3 flex flex-wrap justify-center gap-2"
        role="group"
      >
        {HORIZONS.map((days) => {
          const isAvailable = days <= 30;

          return (
            <button
              aria-disabled={!isAvailable}
              aria-pressed={days === horizon}
              className={`sme-outline-button min-h-7 w-14 text-[11px] ${
                isAvailable ? "" : "opacity-50"
              }`}
              key={days}
              onClick={() => {
                setUnavailableHorizon(isAvailable ? null : days);
                if (isAvailable) setHorizon(days);
              }}
              title={
                isAvailable ? undefined : `A ${days}-day forecast is unavailable`
              }
              type="button"
            >
              {days}D
            </button>
          );
        })}
      </div>
      <p
        aria-live="polite"
        className="mt-3 text-[11px] leading-4 text-(--sme-muted)"
      >
        {unavailableHorizon
          ? `A ${unavailableHorizon}-day forecast is not available. VEXTRO's forecast model covers up to 30 days.`
          : forecast?.method_note}
        {!unavailableHorizon &&
        forecast?.total_units !== null &&
        forecast?.products_without_enough_sales > 0
          ? ` ${forecast.products_without_enough_sales} product(s) without enough sales are left out.`
          : ""}
      </p>
    </SMECard>
  );
}
