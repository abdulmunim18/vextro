import { useCallback } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { getPriceMovement } from "../services/smeDashboardService";
import { formatDay, formatNumber } from "../utils/smeDashboard";
import { SMECard, SMEContent } from "./SMEDashboardParts";

const COMPETITOR_COLORS = [
  "var(--sme-series-1)",
  "var(--sme-series-2)",
  "var(--sme-series-3)",
];
const AXIS_TICK = { fill: "var(--sme-muted)", fontSize: 11 };

function formatAxisPrice(value) {
  const amount = new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 1,
    notation: "compact",
  }).format(value);
  return `Rs. ${amount}`;
}

function LineKey({ color, isDashed }) {
  return (
    <span
      aria-hidden="true"
      className="inline-block w-5 shrink-0"
      style={{ borderTop: `2px ${isDashed ? "dashed" : "solid"} ${color}` }}
    />
  );
}

function PriceTooltip({ active, payload, label, lines }) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;

  return (
    <div className="sme-card min-w-52 p-3 text-xs shadow-lg">
      <p className="mb-2 text-(--sme-muted)">
        {formatDay(label, { year: "numeric" })}
      </p>
      {lines.map((line) => (
        <p
          className="flex items-center justify-between gap-5 py-1"
          key={line.key}
        >
          <span className="flex items-center gap-2">
            <LineKey color={line.color} isDashed={line.isDashed} />
            {line.name}
          </span>
          <span className="font-semibold">
            {point[line.key] === null || point[line.key] === undefined
              ? "No price"
              : `Rs. ${formatNumber(point[line.key])}`}
          </span>
        </p>
      ))}
    </div>
  );
}

function MovementChart({ organizationId, productId, range, platforms }) {
  const request = useSMERequest(
    useCallback(
      () =>
        getPriceMovement(organizationId, productId, {
          start_date: range.start,
          end_date: range.end,
          platforms,
        }),
      [organizationId, productId, range, platforms],
    ),
  );
  const movement = request.data;
  const toNumber = (value) => (value === null ? null : Number(value));
  const lines = [
    movement?.own_price
      ? { key: "own", name: "Your Price", color: "var(--sme-accent-text)" }
      : null,
    {
      key: "average",
      name: "Market Avg.",
      color: "var(--sme-accent-text)",
      isDashed: true,
    },
    ...(movement?.series || []).map((series, index) => ({
      key: `listing-${series.listing_id}`,
      name: series.name,
      color: COMPETITOR_COLORS[index],
    })),
  ].filter(Boolean);
  const points = (movement?.points || []).map((point) => ({
    day: point.day,
    own: movement.own_price ? Number(movement.own_price) : null,
    average: toNumber(point.market_average),
    ...Object.fromEntries(
      Object.entries(point.competitors).map(([listingId, price]) => [
        `listing-${listingId}`,
        toNumber(price),
      ]),
    ),
  }));
  const hasPrices = points.some((point) => point.average !== null);

  return (
    <SMEContent
      empty="There are no competitor prices for this product in these dates."
      isEmpty={Boolean(movement) && !hasPrices}
      request={request}
    >
      <ul className="mb-3 flex flex-wrap gap-x-6 gap-y-2 text-xs">
        {lines.map((line) => (
          <li className="flex items-center gap-2" key={line.key}>
            <LineKey color={line.color} isDashed={line.isDashed} />
            {line.name}
          </li>
        ))}
      </ul>
      <div className="h-56">
        <ResponsiveContainer height="100%" width="100%">
          <LineChart
            data={points}
            margin={{ top: 8, right: 18, bottom: 0, left: 8 }}
          >
            <CartesianGrid
              stroke="var(--sme-line)"
              strokeDasharray="3 3"
              vertical={false}
            />
            <XAxis
              axisLine={false}
              dataKey="day"
              minTickGap={32}
              tick={AXIS_TICK}
              tickFormatter={(value) => formatDay(value)}
              tickLine={false}
            />
            <YAxis
              axisLine={false}
              domain={["auto", "auto"]}
              tick={AXIS_TICK}
              tickFormatter={formatAxisPrice}
              tickLine={false}
              width={72}
            />
            <Tooltip content={<PriceTooltip lines={lines} />} />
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
                strokeDasharray={line.isDashed ? "5 4" : undefined}
                strokeWidth={2}
                type="linear"
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-2 text-[11px] text-(--sme-muted)">
        Your Price is today&apos;s price on every day, because VEXTRO does not
        keep its history. Gaps are days without an in-stock price.
      </p>
    </SMEContent>
  );
}

export default function SMEPriceMovementChart({
  items,
  productId,
  onProductChange,
}) {
  const { organization, range, platforms } = useSMEWorkspace();

  return (
    <SMECard
      action={
        items.length > 0 ? (
          <label>
            <span className="sr-only">Product on the chart</span>
            <select
              className="sme-field !min-h-8 !w-56 !px-2 !text-xs"
              onChange={(event) => onProductChange(Number(event.target.value))}
              value={productId ?? ""}
            >
              {items.map(({ product }) => (
                <option
                  key={product.business_product_id}
                  value={product.business_product_id}
                >
                  {product.name}
                </option>
              ))}
            </select>
          </label>
        ) : null
      }
      id="price-movement"
      info="The last price recorded on each day for up to 3 of the product's competitors, cheapest in stock first. Market Avg. covers all of its monitored competitors in stock."
      title="Competitor Price Movement Over Time"
    >
      {productId ? (
        <MovementChart
          key={productId}
          organizationId={organization.id}
          platforms={platforms}
          productId={productId}
          range={range}
        />
      ) : (
        <p className="grid min-h-40 place-items-center text-center text-sm text-(--sme-muted)">
          Monitor a competitor to see its price movement.
        </p>
      )}
    </SMECard>
  );
}
