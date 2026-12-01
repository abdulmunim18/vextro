import { useCallback, useState } from "react";
import { Link } from "react-router-dom";

import CountUp from "../components/CountUp";
import PriceAlertDialog from "../components/PriceAlertDialog";
import PriceAlertsTable from "../components/PriceAlertsTable";
import {
  SMECard,
  SMEContent,
  SMEPageHeader,
} from "../components/SMEDashboardParts";
import SMEIcon from "../components/SMEIcon";
import { useSMERequest } from "../context/useSMERequest";
import { getConsumerAlerts } from "../services/consumerService";
import { getAlertState } from "../utils/consumerDisplay";

const FILTERS = [
  ["", "All alerts", "bell", "purple"],
  ["active", "Active", "clock", "green"],
  ["reached", "Target reached", "tag", "blue"],
  ["paused", "Paused", "pause", "orange"],
];

export default function PriceAlertsPage() {
  const [filter, setFilter] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const request = useSMERequest(useCallback(() => getConsumerAlerts(), []));
  const alerts = request.data?.items || [];
  const shownAlerts = filter
    ? alerts.filter((alert) => getAlertState(alert) === filter)
    : alerts;
  const notifications = alerts.reduce(
    (total, alert) => total + alert.notification_count,
    0,
  );

  return (
    <>
      <SMEPageHeader
        description="Set a target price and VEXTRO will tell you when it is reached."
        title="Price Alerts"
      />

      <div
        aria-label="Filter alerts"
        className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
        role="group"
      >
        {FILTERS.map(([key, label, icon, tone]) => (
          <button
            aria-pressed={filter === key}
            className={`sme-card sme-lift flex items-center gap-4 p-4 text-left ${
              filter === key ? "!border-(--sme-accent-text)" : ""
            }`}
            key={key || "all"}
            onClick={() => setFilter(key)}
            type="button"
          >
            <span
              className="grid size-12 shrink-0 place-items-center rounded-full"
              data-tone={tone}
            >
              <SMEIcon className="size-6" name={icon} />
            </span>
            <span>
              <span className="block text-xs text-(--sme-muted)">{label}</span>
              <span className="block text-2xl font-bold">
                {request.data ? (
                  <CountUp
                    value={
                      key
                        ? alerts.filter(
                            (alert) => getAlertState(alert) === key,
                          ).length
                        : alerts.length
                    }
                  />
                ) : (
                  "—"
                )}
              </span>
            </span>
          </button>
        ))}
      </div>

      <div className="mt-5 grid">
        <SMECard
          action={
            <button
              className="sme-primary-button flex min-h-9 items-center gap-2 px-4 text-xs"
              onClick={() => setIsCreating(true)}
              type="button"
            >
              <SMEIcon className="size-4" name="plus" />
              Create New Alert
            </button>
          }
          info="A product alert watches its cheapest offer in stock. An alert on one store offer watches only that offer. After a target is reached, choose Watch again to be notified again."
          subtitle={
            notifications > 0
              ? `(${notifications} ${
                  notifications === 1 ? "notification" : "notifications"
                } sent)`
              : undefined
          }
          title={FILTERS.find(([key]) => key === filter)[1]}
        >
          <SMEContent
            empty={
              alerts.length === 0
                ? "You have no price alerts yet. Create one to start watching a price."
                : "No alerts match this filter."
            }
            isEmpty={shownAlerts.length === 0}
            request={request}
          >
            <PriceAlertsTable
              alerts={shownAlerts}
              onChanged={request.reload}
            />
          </SMEContent>
          <p className="mt-4 border-t border-(--sme-line) pt-3 text-xs text-(--sme-muted)">
            Choose how you are notified in{" "}
            <Link className="sme-link" to="/settings#notification-settings">
              Settings
            </Link>
            .
          </p>
        </SMECard>
      </div>

      {isCreating ? (
        <PriceAlertDialog
          onClose={() => setIsCreating(false)}
          onSaved={request.reload}
        />
      ) : null}
    </>
  );
}
