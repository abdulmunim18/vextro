import { Link } from "react-router-dom";

import { ALERT_TYPES, formatTimeAgo } from "../utils/smeDashboard";
import SMEIcon from "./SMEIcon";

function getAlertPath(alert) {
  if (alert.type === "low_stock") return "/sme/inventory";
  // A newly found listing is not monitored yet; it is added on this page.
  if (alert.type === "new_listing") return "/sme/competitors";
  if (alert.business_product_id) {
    return `/sme/pricing-advisor?product=${alert.business_product_id}`;
  }
  return "/sme/pricing-advisor";
}

export default function SMEAlertRows({ alerts }) {
  return (
    <ul className="divide-y divide-(--sme-line) border-t border-(--sme-line)">
      {alerts.map((alert) => {
        const type = ALERT_TYPES[alert.type];

        return (
          <li key={alert.id}>
            <Link
              className="flex items-center gap-3 py-3 hover:bg-(--sme-soft)"
              to={getAlertPath(alert)}
            >
              <span
                className="grid size-9 shrink-0 place-items-center rounded-full"
                data-tone={type.tone}
              >
                <SMEIcon className="size-4.5" name={type.icon} />
              </span>
              <span className="min-w-0 flex-1 text-xs leading-5">
                <strong className="font-semibold">{alert.title}</strong>{" "}
                {alert.message}
              </span>
              <time
                className="shrink-0 text-[11px] text-(--sme-muted)"
                dateTime={alert.occurred_at || undefined}
                title={
                  alert.occurred_at
                    ? new Date(alert.occurred_at).toLocaleString()
                    : "Current stock level"
                }
              >
                {formatTimeAgo(alert.occurred_at)}
              </time>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
