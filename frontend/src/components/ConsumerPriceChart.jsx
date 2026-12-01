import { useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  formatRupees,
  getMarketplaceColor,
  getPriceDomain,
} from "../utils/consumerDisplay";
import { formatDay } from "../utils/smeDashboard";

const AXIS_TICK = { fill: "var(--sme-muted)", fontSize: 11 };

function formatAxisPrice(value) {
  const amount = new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 2,
    notation: "compact",
  }).format(value);
  return `Rs. ${amount}`;
}

function ChartTooltip({ active, payload, label, lines, currency }) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;

  return (
    <div className="sme-card min-w-44 p-3 text-xs shadow-lg">
      <p className="mb-1.5 text-(--sme-muted)">
        {formatDay(label, { year: "numeric" })}
      </p>
      {lines.map((line) => (
        <p
          className="flex items-center justify-between gap-5 py-0.5"
          key={line.key}
        >
          <span className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className="size-2 rounded-full"
              style={{ background: line.color }}
            />
            {line.name}
          </span>
          <strong>
            {point[line.key] === null
              ? "Not in stock"
              : formatRupees(point[line.key], currency)}
          </strong>
        </p>
      ))}
    </div>
  );
}

// Daily lowest in-stock prices. `byMarketplace` draws a line for each
// marketplace, which its legend can hide. Otherwise one line is the lowest
// price anywhere.
export default function ConsumerPriceChart({
  trend,
  byMarketplace = false,
  className = "h-56",
}) {
  const [hiddenCodes, setHiddenCodes] = useState([]);
  const allLines = byMarketplace
    ? trend.platforms.map((platform, index) => ({
        key: `price_${platform.code}`,
        code: platform.code,
        name: platform.name,
        color: getMarketplaceColor(platform.code, index),
      }))
    : [
        {
          key: "lowest",
          name: "Lowest price",
          color: "var(--sme-accent-text)",
        },
      ];
  const visibleLines = allLines.filter(
    (line) => !hiddenCodes.includes(line.code),
  );
  // A hidden line must not leave the chart empty.
  const lines = visibleLines.length > 0 ? visibleLines : allLines;
  const toNumber = (value) => (value === null ? null : Number(value));
  const points = trend.points.map((point) => ({
    day: point.day,
    lowest: toNumber(point.lowest),
    ...Object.fromEntries(
      Object.entries(point.prices).map(([code, price]) => [
        `price_${code}`,
        toNumber(price),
      ]),
    ),
  }));

  if (!points.some((point) => point.lowest !== null)) {
    return (
      <p
        className={`${className} grid place-items-center p-4 text-center text-sm text-(--sme-muted)`}
      >
        No in-stock price was recorded in these dates.
      </p>
    );
  }

  const shownPrices = points
    .flatMap((point) => lines.map((line) => point[line.key] ?? null))
    .filter((price) => price !== null);

  function toggle(code) {
    setHiddenCodes((current) =>
      current.includes(code)
        ? current.filter((item) => item !== code)
        : [...current, code],
    );
  }

  return (
    <>
      {byMarketplace ? (
        <div
          aria-label="Marketplaces on the chart"
          className="mb-3 flex flex-wrap gap-2"
          role="group"
        >
          {allLines.map((line) => {
            const isShown = lines.includes(line);

            return (
              <button
                aria-pressed={isShown}
                className={`flex min-h-7 items-center gap-2 rounded-md px-2 text-xs hover:bg-(--sme-soft) ${
                  isShown ? "" : "text-(--sme-muted) line-through"
                }`}
                key={line.code}
                onClick={() => toggle(line.code)}
                title={
                  isShown ? `Hide ${line.name}` : `Show ${line.name}`
                }
                type="button"
              >
                <span
                  aria-hidden="true"
                  className="h-0.5 w-5"
                  style={{
                    background: isShown ? line.color : "var(--sme-line)",
                  }}
                />
                {line.name}
              </button>
            );
          })}
        </div>
      ) : null}
      <div className={className}>
        <ResponsiveContainer height="100%" width="100%">
          <LineChart
            data={points}
            margin={{ top: 8, right: 16, bottom: 0, left: 4 }}
          >
            <CartesianGrid
              stroke="var(--sme-line)"
              strokeDasharray="3 3"
              vertical={false}
            />
            <XAxis
              axisLine={false}
              dataKey="day"
              minTickGap={36}
              tick={AXIS_TICK}
              tickFormatter={(value) => formatDay(value)}
              tickLine={false}
            />
            <YAxis
              axisLine={false}
              domain={getPriceDomain(shownPrices)}
              tick={AXIS_TICK}
              tickFormatter={formatAxisPrice}
              tickLine={false}
              width={88}
            />
            <Tooltip
              content={<ChartTooltip currency={trend.currency} lines={lines} />}
              cursor={{
                stroke: "var(--sme-muted)",
                strokeDasharray: "3 3",
              }}
            />
            {lines.map((line) => (
              <Line
                activeDot={{ r: 5, stroke: "var(--sme-card)", strokeWidth: 2 }}
                connectNulls={false}
                dataKey={line.key}
                dot={
                  points.length <= 31
                    ? { r: 2.5, fill: line.color, strokeWidth: 0 }
                    : false
                }
                isAnimationActive={false}
                key={line.key}
                name={line.name}
                stroke={line.color}
                strokeWidth={2}
                type="linear"
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}
