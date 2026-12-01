import { useEffect, useRef, useState } from "react";
import { Link, NavLink } from "react-router-dom";

import "../sme-workspace.css";
import { useWorkspacePreferences } from "../context/useWorkspacePreferences";
import NotificationBell from "./NotificationBell";
import { SMEDialog } from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";
import SMEMarketplaceFilters from "./SMEMarketplaceFilters";

function VextroMark() {
  return (
    <svg
      aria-hidden="true"
      className="h-9 w-11 shrink-0"
      fill="none"
      viewBox="0 0 48 38"
    >
      <path d="M2 2h12l11 24-6 10L2 2Z" fill="#8f7bf7" />
      <path d="M46 2H34L19 36h9L46 2Z" fill="#5f33d6" />
      <path d="M20 2h10L19 27l-5-11 6-14Z" fill="#6f8ff8" opacity="0.85" />
    </svg>
  );
}

function SidebarLinks({ items, label, onNavigate }) {
  return (
    <nav aria-label={label} className="grid gap-1.5">
      {items.map(({ name, to, icon, end = false }) => (
        <NavLink
          className={({ isActive }) =>
            `group flex min-h-10 items-center gap-4 rounded-md px-4 text-sm transition ${
              isActive
                ? "bg-(--sme-accent) font-semibold text-white shadow-md shadow-(--sme-accent)/20"
                : "text-(--sme-ink) hover:bg-(--sme-accent-soft) hover:text-(--sme-accent-text)"
            }`
          }
          end={end}
          key={to}
          onClick={onNavigate}
          to={to}
        >
          <SMEIcon
            className="size-5 shrink-0 transition-transform group-hover:scale-110"
            name={icon}
          />
          {name}
        </NavLink>
      ))}
    </nav>
  );
}

function Sidebar({
  label,
  navigation,
  utilityNavigation,
  upgradeText,
  onNavigate,
  onUpgrade,
}) {
  return (
    <div className="flex min-h-full flex-col bg-(--sme-card) px-3.5 py-6">
      <Link className="block px-3" onClick={onNavigate} to="/">
        <span className="flex items-center gap-3">
          <VextroMark />
          <strong className="text-[28px] font-extrabold leading-none tracking-wide">
            VEXTRO
          </strong>
        </span>
        <span className="mt-3 block text-[13px] leading-[1.6] text-(--sme-muted)">
          AI-Powered Multi-Platform
          <br />
          E-Commerce Market Intelligence
        </span>
      </Link>

      <div className="mt-6">
        <SidebarLinks
          items={navigation}
          label={`${label} workspace`}
          onNavigate={onNavigate}
        />
      </div>

      <div className="mt-6 border-t border-(--sme-line) pt-5">
        <SidebarLinks
          items={utilityNavigation}
          label={`${label} account`}
          onNavigate={onNavigate}
        />
      </div>

      <div className="mt-auto pt-7">
        <section className="rounded-lg p-4" data-tone="purple">
          <h2 className="flex items-center gap-3 text-sm font-semibold text-(--sme-ink)">
            <SMEIcon
              className="size-5 text-(--sme-accent-text)"
              name="sparkle"
            />
            Unlock Pro Insights
          </h2>
          <p className="mt-3 text-[13px] leading-6 text-(--sme-muted)">
            {upgradeText}
          </p>
          <button
            className="sme-primary-button mt-4 min-h-10 w-full text-sm"
            onClick={onUpgrade}
            type="button"
          >
            Upgrade to Pro
          </button>
        </section>
      </div>
    </div>
  );
}

function ProfileMenu({ user, role, settingsPath, onLogout, isLoggingOut }) {
  const containerRef = useRef(null);
  const [isOpen, setIsOpen] = useState(false);
  const name = user?.full_name || role;

  useEffect(() => {
    if (!isOpen) return undefined;

    function closeOutside(event) {
      if (!containerRef.current?.contains(event.target)) setIsOpen(false);
    }

    function closeOnEscape(event) {
      if (event.key === "Escape") setIsOpen(false);
    }

    document.addEventListener("mousedown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);

    return () => {
      document.removeEventListener("mousedown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [isOpen]);

  return (
    <div className="relative" ref={containerRef}>
      <button
        aria-expanded={isOpen}
        aria-label="Profile menu"
        className="flex items-center gap-3 text-left"
        onClick={() => setIsOpen((current) => !current)}
        type="button"
      >
        <span
          className="grid size-11 shrink-0 place-items-center rounded-full text-base font-bold"
          data-tone="purple"
        >
          {name.trim().charAt(0).toUpperCase()}
        </span>
        <span className="hidden max-w-36 sm:block">
          <strong className="block truncate text-sm font-semibold">
            {name}
          </strong>
          <span className="block text-xs text-(--sme-muted)">{role}</span>
        </span>
        <SMEIcon
          className={`size-4 transition ${isOpen ? "rotate-180" : ""}`}
          name="chevronDown"
        />
      </button>

      {isOpen ? (
        <div className="sme-card sme-pop absolute right-0 top-full z-50 mt-3 w-60 p-2 shadow-xl">
          <div className="border-b border-(--sme-line) px-3 pb-3 pt-1">
            <p className="truncate text-sm font-semibold">{name}</p>
            <p className="truncate text-xs text-(--sme-muted)">
              {user?.username ? `@${user.username}` : user?.email}
            </p>
          </div>
          <Link
            className="mt-1 flex min-h-10 items-center gap-3 rounded-md px-3 text-sm hover:bg-(--sme-soft)"
            onClick={() => setIsOpen(false)}
            to={settingsPath}
          >
            <SMEIcon className="size-4.5" name="gear" />
            Settings
          </Link>
          <button
            className="flex min-h-10 w-full items-center gap-3 rounded-md px-3 text-left text-sm text-(--sme-red) hover:bg-(--sme-red-soft)"
            disabled={isLoggingOut}
            onClick={onLogout}
            type="button"
          >
            <SMEIcon className="size-4.5" name="logout" />
            {isLoggingOut ? "Logging out..." : "Logout"}
          </button>
        </div>
      ) : null}
    </div>
  );
}

// The sidebar and top bar shared by the SME and consumer workspaces.
export default function WorkspaceShell({
  label,
  navigation,
  utilityNavigation,
  upgradeText,
  settingsPath,
  notificationsPath,
  search,
  role,
  user,
  onLogout,
  isLoggingOut,
  children,
}) {
  const { theme, toggleTheme } = useWorkspacePreferences();
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [isUpgradeOpen, setIsUpgradeOpen] = useState(false);
  const isDark = theme === "dark";
  const sidebar = { label, navigation, utilityNavigation, upgradeText };

  function openUpgrade() {
    setIsSidebarOpen(false);
    setIsUpgradeOpen(true);
  }

  return (
    <div
      className="sme-workspace min-h-screen lg:grid lg:grid-cols-[264px_minmax(0,1fr)]"
      data-theme={theme}
    >
      <aside className="fixed inset-y-0 left-0 hidden w-[264px] overflow-y-auto border-r border-(--sme-line) bg-(--sme-card) lg:block">
        <Sidebar {...sidebar} onUpgrade={openUpgrade} />
      </aside>

      {isSidebarOpen ? (
        <div className="fixed inset-0 z-[70] lg:hidden">
          <button
            aria-label={`Close ${label} navigation`}
            className="absolute inset-0 bg-black/40"
            onClick={() => setIsSidebarOpen(false)}
            type="button"
          />
          <aside className="relative h-full w-[min(84vw,290px)] overflow-y-auto bg-(--sme-card) shadow-2xl">
            <Sidebar
              {...sidebar}
              onNavigate={() => setIsSidebarOpen(false)}
              onUpgrade={openUpgrade}
            />
          </aside>
        </div>
      ) : null}

      <div className="min-w-0 lg:col-start-2">
        <header className="sme-topbar sticky top-0 z-50 border-b border-(--sme-line) bg-(--sme-card)">
          <div className="flex min-h-[90px] flex-wrap items-center gap-3 px-4 py-4 sm:gap-5 sm:px-6 xl:px-8">
            <button
              aria-label={`Open ${label} navigation`}
              className="sme-outline-button grid size-11 shrink-0 place-items-center lg:hidden"
              onClick={() => setIsSidebarOpen(true)}
              type="button"
            >
              <SMEIcon name="menu" />
            </button>

            {search}
            <SMEMarketplaceFilters className="hidden xl:flex" />

            <div className="ml-auto flex items-center gap-2 sm:gap-3">
              <button
                aria-label={
                  isDark ? "Use the light theme" : "Use the dark theme"
                }
                className="grid size-10 place-items-center rounded-md text-(--sme-muted) hover:bg-(--sme-soft)"
                onClick={toggleTheme}
                type="button"
              >
                <SMEIcon className="size-5.5" name={isDark ? "moon" : "sun"} />
              </button>
              <NotificationBell fallbackPath={notificationsPath} />
              <span
                aria-hidden="true"
                className="hidden h-11 border-l border-(--sme-line) sm:block"
              />
              <ProfileMenu
                isLoggingOut={isLoggingOut}
                onLogout={onLogout}
                role={role}
                settingsPath={settingsPath}
                user={user}
              />
            </div>
          </div>
        </header>

        <main className="min-w-0 px-4 py-6 sm:px-6 xl:px-8">{children}</main>
      </div>

      {isUpgradeOpen ? (
        <SMEDialog
          onClose={() => setIsUpgradeOpen(false)}
          title="VEXTRO Pro is not available yet"
        >
          <p className="text-sm leading-6 text-(--sme-muted)">
            There is no Pro plan or billing in VEXTRO at the moment, so nothing
            will be charged. Every feature in this workspace is included in
            your current account.
          </p>
          <button
            className="sme-primary-button mt-5 min-h-10 px-5 text-sm"
            onClick={() => setIsUpgradeOpen(false)}
            type="button"
          >
            Got it
          </button>
        </SMEDialog>
      ) : null}
    </div>
  );
}
