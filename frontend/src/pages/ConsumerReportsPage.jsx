import { useCallback, useState } from "react";
import { useSearchParams } from "react-router-dom";

import CountUp from "../components/CountUp";
import PriceDropList from "../components/PriceDropList";
import {
  SMECard,
  SMEContent,
  SMEPageHeader,
} from "../components/SMEDashboardParts";
import SMEIcon from "../components/SMEIcon";
import { useSMERequest } from "../context/useSMERequest";
import { useToast } from "../context/useToast";
import { useWorkspacePreferences } from "../context/useWorkspacePreferences";
import {
  getConsumerDashboard,
  getPriceDrops,
  getTrackedProducts,
} from "../services/consumerService";
import { getSmeErrorMessage } from "../utils/smeError";

const PAGE_SIZE = 20;

// A quote mark stops a spreadsheet from running a store's text as a formula.
function toCsvCell(value) {
  let text = String(value ?? "");
  if (typeof value === "string" && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return `"${text.replaceAll('"', '""')}"`;
}

function downloadCsv(filename, rows) {
  const csv = rows.map((row) => row.map(toCsvCell).join(",")).join("\r\n");
  // The byte order mark makes Excel read the file as UTF-8.
  const url = URL.createObjectURL(
    new Blob(["﻿", csv], { type: "text/csv;charset=utf-8" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function DropsReport({ scope }) {
  const { range, platforms } = useWorkspacePreferences();
  const [offset, setOffset] = useState(0);
  const request = useSMERequest(
    useCallback(
      () =>
        getPriceDrops({
          scope,
          start_date: range.start,
          end_date: range.end,
          platforms,
          limit: PAGE_SIZE,
          offset,
        }),
      [scope, range, platforms, offset],
    ),
  );
  const { items = [], total = 0 } = request.data || {};

  return (
    <SMEContent
      empty={
        scope === "tracked"
          ? "Your tracked products have no price drops in these dates."
          : "No price drops were recorded in these dates."
      }
      isEmpty={items.length === 0}
      request={request}
    >
      <PriceDropList
        className="grid gap-x-8 divide-y divide-(--sme-line) lg:grid-cols-2 lg:divide-y-0"
        drops={items}
      />
      {total > PAGE_SIZE ? (
        <div className="mt-4 flex items-center justify-between gap-3 text-xs text-(--sme-muted)">
          <span>
            Showing {offset + 1} to {offset + items.length} of {total}
          </span>
          <span className="flex gap-2">
            <button
              className="sme-outline-button min-h-8 px-3"
              disabled={offset === 0}
              onClick={() => setOffset(offset - PAGE_SIZE)}
              type="button"
            >
              Newer
            </button>
            <button
              className="sme-outline-button min-h-8 px-3"
              disabled={offset + PAGE_SIZE >= total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
              type="button"
            >
              Older
            </button>
          </span>
        </div>
      ) : null}
    </SMEContent>
  );
}

export default function ConsumerReportsPage() {
  const { range, platforms } = useWorkspacePreferences();
  const showToast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const [isExporting, setIsExporting] = useState(false);
  const scope = searchParams.get("scope") === "market" ? "market" : "tracked";
  const request = useSMERequest(
    useCallback(
      () =>
        getConsumerDashboard({
          start_date: range.start,
          end_date: range.end,
          platforms,
        }),
      [range, platforms],
    ),
  );
  const report = request.data;

  async function handleExport() {
    setIsExporting(true);

    try {
      const { items } = await getTrackedProducts({ platforms });

      if (items.length === 0) {
        showToast("Track a product first, then export your report.");
        return;
      }

      downloadCsv("vextro-tracked-products.csv", [
        [
          "Product",
          "Brand",
          "Category",
          "Lowest price",
          "Currency",
          "Platform",
          "Change vs last 7 days (%)",
          "Offers in stock",
          "In watchlist",
          "Active alerts",
          "Tracked since",
        ],
        ...items.map((item) => [
          item.product.name,
          item.product.brand_name,
          item.product.category_name,
          item.lowest_price === null ? "" : Number(item.lowest_price),
          item.currency,
          item.platform,
          item.change_percentage === null
            ? ""
            : Number(item.change_percentage),
          item.available_offers,
          item.is_watchlisted ? "Yes" : "No",
          item.active_alerts,
          item.tracked_since.slice(0, 10),
        ]),
      ]);
      showToast("Your report was downloaded.");
    } catch (error) {
      showToast(getSmeErrorMessage(error, "The report was not created."), {
        isError: true,
      });
    } finally {
      setIsExporting(false);
    }
  }

  return (
    <>
      <SMEPageHeader
        description="Your tracking, alerts and recorded price drops for the selected dates."
        showDates
        title="Reports"
      />

      <div className="grid">
        <SMECard
          action={
            <button
              className="sme-primary-button flex min-h-9 items-center gap-2 px-4 text-xs"
              disabled={isExporting}
              onClick={handleExport}
              type="button"
            >
              <SMEIcon className="size-4" name="download" />
              {isExporting ? "Preparing..." : "Export tracked products (CSV)"}
            </button>
          }
          info="Price drops use the selected dates. The other figures show your account now."
          title="Summary"
        >
          <SMEContent request={request}>
            {report ? (
              <dl className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
                {[
                  ["Tracked products", report.metrics.tracked_products.value],
                  ["Price drops", report.metrics.price_drops.value],
                  ["Targets reached", report.triggered_alerts],
                  ["Paused alerts", report.paused_alerts],
                  ["Notifications sent", report.notifications_sent],
                ].map(([label, value]) => (
                  <div className="rounded-lg bg-(--sme-soft) p-4" key={label}>
                    <dt className="text-xs text-(--sme-muted)">{label}</dt>
                    <dd className="mt-1 text-2xl font-bold">
                      <CountUp value={value} />
                    </dd>
                  </div>
                ))}
              </dl>
            ) : null}
          </SMEContent>
        </SMECard>
      </div>

      <div className="mt-5 grid">
        <SMECard
          action={
            <div
              aria-label="Which price drops to show"
              className="flex gap-2"
              role="group"
            >
              {[
                ["tracked", "My products"],
                ["market", "Market"],
              ].map(([key, label]) => (
                <button
                  aria-pressed={scope === key}
                  className="sme-outline-button min-h-8 px-3 text-xs"
                  key={key}
                  onClick={() =>
                    setSearchParams({ scope: key }, { replace: true })
                  }
                  type="button"
                >
                  {label}
                </button>
              ))}
            </div>
          }
          info="Recorded drops on offers that were in stock. The same drop on several offers of one seller counts once."
          title="Price Drops"
        >
          <DropsReport
            key={`${scope}:${range.start}:${range.end}:${platforms.join()}`}
            scope={scope}
          />
        </SMECard>
      </div>
    </>
  );
}
