import { useSearchParams } from "react-router-dom";

import { SMEPageHeader } from "../components/SMEDashboardParts";
import SMEDemandForecast from "../components/SMEDemandForecast";
import SMEReorderRecommendations from "../components/SMEReorderRecommendations";

export default function SMEForecastPage() {
  const [searchParams] = useSearchParams();
  const categoryId = searchParams.get("category") || "";

  return (
    <>
      <SMEPageHeader
        description="Estimate the units you may sell next, based on the sales you have imported."
        title="Demand Forecast"
      />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <SMEDemandForecast
          chartClassName="h-80"
          initialCategoryId={categoryId}
          key={categoryId}
        />
        <SMEReorderRecommendations limit={3} />
      </div>
    </>
  );
}
