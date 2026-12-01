import { useEffect } from "react";
import { Outlet, useLocation } from "react-router-dom";

import { SMECard, SMEPageHeader } from "../components/SMEDashboardParts";
import SMEOrganizationForm from "../components/SMEOrganizationForm";
import { useSMEWorkspace } from "../context/useSMEWorkspace";

// Pages and their cards load after navigation, so a linked section may not
// exist yet. Scrolling stops as soon as the user moves the page.
function useHashScroll(isReady) {
  const { hash, key } = useLocation();

  useEffect(() => {
    if (!hash || !isReady) return undefined;

    const id = decodeURIComponent(hash.slice(1));
    const stopAt = Date.now() + 2500;

    function scroll() {
      document
        .getElementById(id)
        ?.scrollIntoView({ behavior: "instant", block: "start" });
      if (Date.now() > stopAt) stop();
    }

    function stop() {
      window.clearInterval(intervalId);
      window.removeEventListener("wheel", stop);
      window.removeEventListener("touchstart", stop);
      window.removeEventListener("pointerdown", stop);
      window.removeEventListener("keydown", stop);
    }

    const intervalId = window.setInterval(scroll, 150);
    window.addEventListener("wheel", stop, { passive: true });
    window.addEventListener("touchstart", stop, { passive: true });
    window.addEventListener("pointerdown", stop);
    window.addEventListener("keydown", stop);

    return stop;
  }, [hash, isReady, key]);
}

// Wraps every SME section. A section opens only when there is a business to
// show, so sections can rely on `organization` being set.
function SMEPage() {
  const { organization, isLoading, errorMessage, loadOrganizations } =
    useSMEWorkspace();

  useHashScroll(Boolean(organization));

  if (organization) {
    // The key starts each section afresh when the business changes.
    return (
      <div key={organization.id}>
        <Outlet />
      </div>
    );
  }

  if (isLoading) {
    return (
      <p className="py-20 text-center text-sm text-(--sme-muted)" role="status">
        Loading your workspace...
      </p>
    );
  }

  if (errorMessage) {
    return (
      <SMECard title="Your businesses could not be loaded">
        <p className="text-sm text-(--sme-red)" role="alert">
          {errorMessage}
        </p>
        <button
          className="sme-primary-button mt-4 min-h-10 self-start px-5 text-sm"
          onClick={loadOrganizations}
          type="button"
        >
          Try again
        </button>
      </SMECard>
    );
  }

  return (
    <div className="mx-auto max-w-xl">
      <SMEPageHeader
        description="Add your business first. You can then add products, monitor competitors and import sales."
        title="Create your SME workspace"
      />
      <SMECard title="Business details">
        <SMEOrganizationForm />
      </SMECard>
    </div>
  );
}

export default SMEPage;
