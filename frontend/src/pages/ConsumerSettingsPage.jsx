import { useEffect } from "react";
import { useLocation } from "react-router-dom";

import NotificationSettings from "../components/NotificationSettings";
import SMEAccountSettings from "../components/SMEAccountSettings";
import { SMEPageHeader } from "../components/SMEDashboardParts";

export default function ConsumerSettingsPage() {
  const { hash, key } = useLocation();

  useEffect(() => {
    if (!hash) return undefined;

    // Every navigation scrolls to the top first, so this runs after it.
    const timeoutId = window.setTimeout(
      () =>
        document
          .getElementById(decodeURIComponent(hash.slice(1)))
          ?.scrollIntoView({ block: "start" }),
      300,
    );
    return () => window.clearTimeout(timeoutId);
  }, [hash, key]);

  return (
    <>
      <SMEPageHeader
        description="Manage your profile, password and notifications."
        title="Settings"
      />
      <SMEAccountSettings />
      <div className="sme-panels scroll-mt-28" id="notification-settings">
        <NotificationSettings />
      </div>
    </>
  );
}
