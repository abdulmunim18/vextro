import NotificationSettings from "../components/NotificationSettings";
import SMEAccountSettings from "../components/SMEAccountSettings";
import { SMECard, SMEPageHeader } from "../components/SMEDashboardParts";
import SMEOrganizationForm from "../components/SMEOrganizationForm";
import { useSMEWorkspace } from "../context/useSMEWorkspace";

export default function SMESettingsPage() {
  const { organization, organizations, selectOrganization } =
    useSMEWorkspace();

  return (
    <>
      <SMEPageHeader
        description="Manage your profile, password, businesses and notifications."
        title="Settings"
      />
      <SMEAccountSettings />
      <div className="grid items-start gap-5 xl:grid-cols-2">
        <SMECard title="Your businesses">
          <p className="mb-4 text-sm leading-6 text-(--sme-muted)">
            Each business has its own products, competitors and sales. Choose
            the one to show in the workspace.
          </p>
          <ul className="grid gap-2">
            {organizations.map((item) => {
              const isSelected = item.id === organization?.id;

              return (
                <li key={item.id}>
                  <button
                    aria-pressed={isSelected}
                    className="sme-outline-button flex min-h-14 w-full items-center justify-between gap-4 px-4 text-left"
                    onClick={() => selectOrganization(item.id)}
                    type="button"
                  >
                    <span className="min-w-0">
                      <strong className="block truncate text-sm">
                        {item.name}
                      </strong>
                      <span className="text-xs text-(--sme-muted)">
                        {item.industry || "Industry not specified"}
                      </span>
                    </span>
                    {isSelected ? (
                      <span
                        className="rounded px-2 py-1 text-xs"
                        data-tone="purple"
                      >
                        Selected
                      </span>
                    ) : null}
                  </button>
                </li>
              );
            })}
          </ul>
        </SMECard>
        <SMECard title="Add another business">
          <SMEOrganizationForm />
        </SMECard>
      </div>
      <div
        className="sme-panels mt-5 scroll-mt-28"
        id="notification-settings"
      >
        <NotificationSettings />
      </div>
    </>
  );
}
