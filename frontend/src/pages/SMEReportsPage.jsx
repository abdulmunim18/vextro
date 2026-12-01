import { useCallback } from "react";

import { SMEPageHeader } from "../components/SMEDashboardParts";
import SMECompetitorIntelligence from "../components/SMECompetitorIntelligence";
import SMEMarketSnapshot from "../components/SMEMarketSnapshot";
import SMESalesAnalytics from "../components/SMESalesAnalytics";
import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { getDashboard } from "../services/smeDashboardService";

export default function SMEReportsPage() {
  const { organization, range, platforms } = useSMEWorkspace();
  const organizationId = organization.id;
  const request = useSMERequest(
    useCallback(
      () =>
        getDashboard(organizationId, {
          start_date: range.start,
          end_date: range.end,
          platforms,
        }),
      [organizationId, range, platforms],
    ),
  );

  return (
    <>
      <SMEPageHeader
        description="Market, competitor and sales reports. The dates here apply to the Market Snapshot; Sales Analytics has its own."
        showDates
        title="Reports"
      />
      <SMEMarketSnapshot id="market" request={request} />
      <div
        className="sme-panels mt-5 scroll-mt-28"
        id="competitors"
      >
        <SMECompetitorIntelligence organizationId={organizationId} />
      </div>
      <div className="sme-panels mt-5 scroll-mt-28" id="sales">
        <SMESalesAnalytics
          organizationId={organizationId}
          organizationName={organization.name}
        />
      </div>
    </>
  );
}
