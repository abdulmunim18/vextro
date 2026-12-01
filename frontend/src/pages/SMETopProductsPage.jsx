import { useCallback } from "react";
import { Link } from "react-router-dom";

import {
  SMECard,
  SMEContent,
  SMEPageHeader,
} from "../components/SMEDashboardParts";
import SMETopProductsTable from "../components/SMETopProductsTable";
import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { getTopProducts } from "../services/smeDashboardService";
import { formatDay } from "../utils/smeDashboard";

export default function SMETopProductsPage() {
  const { organization, range } = useSMEWorkspace();
  const organizationId = organization.id;
  const request = useSMERequest(
    useCallback(
      () =>
        getTopProducts(organizationId, {
          start_date: range.start,
          end_date: range.end,
        }),
      [organizationId, range],
    ),
  );
  const { items = [], total = 0, latest_sale_date: latestSale } =
    request.data || {};

  return (
    <>
      <SMEPageHeader
        description="Your best-selling products by revenue, from the sales you have imported."
        showDates
        title="Top Products"
      />
      <SMECard
        subtitle={
          total > items.length
            ? `(top ${items.length} of ${total})`
            : undefined
        }
        title="Top Performing Products"
      >
        <SMEContent
          empty={
            <>
              <p>
                {latestSale
                  ? `There are no sales in these dates. Your last imported sale was on ${formatDay(
                      latestSale,
                      { year: "numeric" },
                    )}.`
                  : "Import your sales to see your best products."}
              </p>
              <Link
                className="sme-link mt-2 inline-block"
                to="/sme/integrations#sales-import"
              >
                Import sales
              </Link>
            </>
          }
          isEmpty={items.length === 0}
          request={request}
        >
          <SMETopProductsTable
            days={request.data?.period.days}
            items={items}
          />
        </SMEContent>
      </SMECard>
    </>
  );
}
