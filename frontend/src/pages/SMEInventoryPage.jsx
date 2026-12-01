import { useCallback, useState } from "react";

import SMEBusinessProducts from "../components/SMEBusinessProducts";
import { SMEPageHeader } from "../components/SMEDashboardParts";
import SMEInventoryAdvice from "../components/SMEInventoryAdvice";
import SMEReorderRecommendations from "../components/SMEReorderRecommendations";
import { useSMEWorkspace } from "../context/useSMEWorkspace";

export default function SMEInventoryPage() {
  const { organization } = useSMEWorkspace();
  const [productsRevision, setProductsRevision] = useState(0);
  const handleProductsChanged = useCallback(
    () => setProductsRevision((revision) => revision + 1),
    [],
  );

  return (
    <>
      <SMEPageHeader
        description="Manage your products, stock and reorder levels, and see what to reorder next."
        title="Inventory"
      />
      <SMEReorderRecommendations revision={productsRevision} />
      <div className="sme-panels mt-5 scroll-mt-28" id="products">
        <SMEBusinessProducts
          onProductsChanged={handleProductsChanged}
          organizationId={organization.id}
          organizationName={organization.name}
        />
        <SMEInventoryAdvice
          organizationId={organization.id}
          productsRevision={productsRevision}
        />
      </div>
    </>
  );
}
