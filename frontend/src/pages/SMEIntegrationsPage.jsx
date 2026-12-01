import { useCallback } from "react";
import { Link } from "react-router-dom";

import {
  SMECard,
  SMEContent,
  SMEPageHeader,
} from "../components/SMEDashboardParts";
import SMEIcon from "../components/SMEIcon";
import SMESalesImport from "../components/SMESalesImport";
import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { getDashboard } from "../services/smeDashboardService";

export default function SMEIntegrationsPage() {
  const { organization } = useSMEWorkspace();
  const organizationId = organization.id;
  const request = useSMERequest(
    useCallback(() => getDashboard(organizationId, {}), [organizationId]),
  );
  const marketplaces = request.data?.market_snapshot.platforms || [];

  return (
    <>
      <SMEPageHeader
        description="See where market data comes from, and import your own products and sales."
        title="Integrations"
      />
      <div className="grid gap-5 lg:grid-cols-2">
        <SMECard
          info="VEXTRO collects public listings from these marketplaces. They are not connected to your seller accounts."
          title="Marketplace data"
        >
          <SMEContent
            empty="No marketplace data is available yet."
            isEmpty={marketplaces.length === 0}
            request={request}
          >
            <ul className="grid gap-2 sm:grid-cols-2">
              {marketplaces.map((name) => (
                <li
                  className="flex items-center gap-3 rounded-md border border-(--sme-line) p-3 text-sm"
                  key={name}
                >
                  <span
                    className="grid size-8 place-items-center rounded-full"
                    data-tone="purple"
                  >
                    <SMEIcon className="size-4" name="store" />
                  </span>
                  {name}
                </li>
              ))}
            </ul>
          </SMEContent>
        </SMECard>

        <SMECard title="Your data">
          <ul className="grid gap-2 text-sm">
            <li>
              <Link
                className="sme-outline-button flex min-h-12 items-center justify-between gap-3 px-4"
                to="/sme/inventory#products"
              >
                Products from a CSV or Excel file
                <SMEIcon className="size-4" name="arrowRight" />
              </Link>
            </li>
            <li>
              <a
                className="sme-outline-button flex min-h-12 items-center justify-between gap-3 px-4"
                href="#sales-import"
              >
                Sales from a CSV file
                <SMEIcon className="size-4" name="chevronDown" />
              </a>
            </li>
          </ul>
          <p className="mt-3 text-xs leading-5 text-(--sme-muted)">
            Importing sales does not change your stock. Update stock on the
            Inventory page.
          </p>
        </SMECard>
      </div>

      <div className="sme-panels mt-5 scroll-mt-28" id="sales-import">
        <SMESalesImport
          organizationId={organizationId}
          organizationName={organization.name}
        />
      </div>
    </>
  );
}
