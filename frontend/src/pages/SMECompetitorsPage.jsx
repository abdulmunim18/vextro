import SMECompetitorMovements from "../components/SMECompetitorMovements";
import SMECompetitorWatchlist from "../components/SMECompetitorWatchlist";
import { SMEPageHeader } from "../components/SMEDashboardParts";
import { useSMEWorkspace } from "../context/useSMEWorkspace";

export default function SMECompetitorsPage() {
  const { organization } = useSMEWorkspace();

  return (
    <>
      <SMEPageHeader
        description="Choose the marketplace listings to compare with your products and follow their prices."
        title="Competitors"
      />
      <SMECompetitorMovements limit={10} />
      <div className="sme-panels mt-5">
        <SMECompetitorWatchlist
          organizationId={organization.id}
          organizationName={organization.name}
        />
      </div>
    </>
  );
}
