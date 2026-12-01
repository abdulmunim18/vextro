import { useCallback, useState } from "react";
import { useSearchParams } from "react-router-dom";

import SMEAlertRows from "../components/SMEAlertRows";
import {
  SMECard,
  SMEContent,
  SMEPageHeader,
} from "../components/SMEDashboardParts";
import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { getSmeAlerts } from "../services/smeDashboardService";
import { ALERT_TYPES } from "../utils/smeDashboard";

const PAGE_SIZE = 20;

function AlertList({ type, onTypeChange }) {
  const { organization, range, platforms } = useSMEWorkspace();
  const organizationId = organization.id;
  const [offset, setOffset] = useState(0);
  const request = useSMERequest(
    useCallback(
      () =>
        getSmeAlerts(organizationId, {
          start_date: range.start,
          end_date: range.end,
          platforms,
          alert_type: type,
          limit: PAGE_SIZE,
          offset,
        }),
      [organizationId, range, platforms, type, offset],
    ),
  );
  const { items = [], total = 0, counts } = request.data || {};
  const allCount = counts
    ? Object.values(counts).reduce((sum, count) => sum + count, 0)
    : null;

  return (
    <SMECard
      action={
        <div
          aria-label="Alert type"
          className="flex flex-wrap gap-2"
          role="group"
        >
          {[["", "All"], ...Object.entries(ALERT_TYPES)].map(([key, value]) => {
            const count = key ? counts?.[key] : allCount;

            return (
              <button
                aria-pressed={key === type}
                className="sme-outline-button min-h-8 px-3 text-xs"
                key={key || "all"}
                onClick={() => onTypeChange(key)}
                type="button"
              >
                {key ? value.label : value}
                {count === null || count === undefined ? "" : ` (${count})`}
              </button>
            );
          })}
        </div>
      }
      info="Price drops come from the listings you monitor. New listings are marketplace listings of products you sell. Price risks are the alerts VEXTRO sent you. Low stock shows your stock now, whatever the dates."
      title="Alerts"
    >
      <SMEContent
        empty="There are no alerts for these dates."
        isEmpty={items.length === 0}
        request={request}
      >
        <SMEAlertRows alerts={items} />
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
    </SMECard>
  );
}

export default function SMEAlertsPage() {
  const { range, platforms } = useSMEWorkspace();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedType = searchParams.get("type") || "";
  const type = ALERT_TYPES[requestedType] ? requestedType : "";

  return (
    <>
      <SMEPageHeader
        description="Low stock, competitor price drops, new listings and price risks in one place."
        showDates
        title="Alerts"
      />
      <AlertList
        key={`${type}:${range.start}:${range.end}:${platforms.join()}`}
        onTypeChange={(nextType) =>
          setSearchParams(nextType ? { type: nextType } : {}, {
            replace: true,
          })
        }
        type={type}
      />
    </>
  );
}
