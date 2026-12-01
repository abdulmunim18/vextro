import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { searchWorkspace } from "../services/smeDashboardService";
import SMEIcon from "./SMEIcon";
import WorkspaceShell from "./WorkspaceShell";

const NAVIGATION = [
  { name: "Overview", to: "/sme", icon: "overview", end: true },
  { name: "Inventory", to: "/sme/inventory", icon: "bag" },
  { name: "Competitors", to: "/sme/competitors", icon: "bell" },
  { name: "Demand Forecast", to: "/sme/demand-forecast", icon: "trend" },
  { name: "Pricing Advisor", to: "/sme/pricing-advisor", icon: "pie" },
  { name: "Reports", to: "/sme/reports", icon: "file" },
  { name: "Alerts", to: "/sme/alerts", icon: "bell" },
  { name: "Top Products", to: "/sme/top-products", icon: "trendDots" },
  { name: "Integrations", to: "/sme/integrations", icon: "swap" },
];

const UTILITY_NAVIGATION = [
  { name: "Settings", to: "/sme/settings", icon: "gear" },
  { name: "Help & Support", to: "/sme/help", icon: "help" },
];

function SearchResults({ organizationId, query, onOpen }) {
  const request = useSMERequest(
    useCallback(
      () => searchWorkspace(organizationId, query),
      [organizationId, query],
    ),
  );

  if (request.error) {
    return (
      <p className="p-4 text-sm text-(--sme-red)" role="alert">
        {request.error}
      </p>
    );
  }

  if (request.isLoading) {
    return <p className="p-4 text-sm text-(--sme-muted)">Searching...</p>;
  }

  const { products, categories, competitors } = request.data;
  const groups = [
    [
      "SKUs and products",
      products.map(({ product, is_monitored: isMonitored }) => ({
        key: product.business_product_id,
        label: product.name,
        detail: product.sku || "No SKU",
        to: isMonitored
          ? `/sme/pricing-advisor?product=${product.business_product_id}`
          : "/sme/inventory#products",
      })),
    ],
    [
      "Categories",
      categories.map((category) => ({
        key: category.id,
        label: category.name,
        detail: "Demand forecast",
        to: `/sme/demand-forecast?category=${category.id}`,
      })),
    ],
    [
      "Competitors",
      competitors.map((competitor) => ({
        key: `${competitor.name}:${competitor.platform}`,
        label: competitor.name,
        detail: `${competitor.platform}, ${competitor.listings} listing${
          competitor.listings === 1 ? "" : "s"
        }`,
        to: "/sme/competitors",
      })),
    ],
  ].filter(([, items]) => items.length > 0);

  if (groups.length === 0) {
    return (
      <p className="p-4 text-sm text-(--sme-muted)">
        Nothing in your workspace matches “{query}”.
      </p>
    );
  }

  return groups.map(([title, items]) => (
    <div className="border-b border-(--sme-line) p-2 last:border-0" key={title}>
      <h3 className="px-2 py-1 text-xs font-semibold text-(--sme-muted)">
        {title}
      </h3>
      {items.map((item) => (
        <button
          className="flex min-h-10 w-full items-center justify-between gap-4 rounded-md px-2 text-left text-sm hover:bg-(--sme-accent-soft)"
          key={item.key}
          onClick={() => onOpen(item.to)}
          type="button"
        >
          <span className="truncate font-medium">{item.label}</span>
          <span className="shrink-0 text-xs text-(--sme-muted)">
            {item.detail}
          </span>
        </button>
      ))}
    </div>
  ));
}

function WorkspaceSearch({ organizationId }) {
  const navigate = useNavigate();
  const inputRef = useRef(null);
  const containerRef = useRef(null);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [isOpen, setIsOpen] = useState(false);

  useEffect(() => {
    const timeoutId = window.setTimeout(() => setQuery(text.trim()), 250);
    return () => window.clearTimeout(timeoutId);
  }, [text]);

  useEffect(() => {
    function handleShortcut(event) {
      if (
        (event.ctrlKey || event.metaKey) &&
        event.key.toLowerCase() === "k"
      ) {
        event.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
      }
    }

    function closeOutside(event) {
      if (!containerRef.current?.contains(event.target)) setIsOpen(false);
    }

    document.addEventListener("keydown", handleShortcut);
    document.addEventListener("mousedown", closeOutside);

    return () => {
      document.removeEventListener("keydown", handleShortcut);
      document.removeEventListener("mousedown", closeOutside);
    };
  }, []);

  function open(to) {
    setIsOpen(false);
    setText("");
    navigate(to);
  }

  return (
    <div
      className="relative order-last w-full min-w-0 md:order-none md:w-auto md:max-w-[670px] md:flex-1"
      onKeyDown={(event) => {
        if (event.key === "Escape") setIsOpen(false);
      }}
      ref={containerRef}
    >
      <label className="sr-only" htmlFor="sme-workspace-search">
        Search your workspace
      </label>
      <span className="pointer-events-none absolute inset-y-0 left-4 grid place-items-center text-(--sme-muted)">
        <SMEIcon name="search" />
      </span>
      <input
        autoComplete="off"
        className="sme-field !min-h-12 !pl-12 md:!pr-20"
        disabled={!organizationId}
        id="sme-workspace-search"
        maxLength={100}
        onChange={(event) => {
          setText(event.target.value);
          setIsOpen(true);
        }}
        onFocus={() => setIsOpen(true)}
        placeholder="Search SKUs, products, categories or competitors..."
        ref={inputRef}
        type="text"
        value={text}
      />
      <kbd className="pointer-events-none absolute right-3 top-1/2 hidden -translate-y-1/2 rounded bg-(--sme-soft) px-2 py-1 font-sans text-xs text-(--sme-muted) md:block">
        Ctrl + K
      </kbd>
      {isOpen && organizationId && text.trim() ? (
        <div className="sme-card absolute inset-x-0 top-full z-50 mt-2 max-h-96 overflow-y-auto shadow-xl">
          {query.length < 2 ? (
            <p className="p-4 text-sm text-(--sme-muted)">
              Type at least 2 characters.
            </p>
          ) : (
            <SearchResults
              onOpen={open}
              organizationId={organizationId}
              query={query}
            />
          )}
        </div>
      ) : null}
    </div>
  );
}

export default function SMEWorkspace({
  children,
  user,
  onLogout,
  isLoggingOut,
}) {
  const { organization } = useSMEWorkspace();
  const { pathname } = useLocation();

  return (
    <WorkspaceShell
      isLoggingOut={isLoggingOut}
      label="SME"
      navigation={NAVIGATION}
      notificationsPath="/sme/alerts"
      onLogout={onLogout}
      role={
        organization && organization.owner_user_id !== user?.id
          ? "Team Member"
          : "Business Owner"
      }
      search={
        <WorkspaceSearch key={pathname} organizationId={organization?.id} />
      }
      settingsPath="/sme/settings"
      upgradeText="Advanced analytics, custom reports and priority support."
      user={user}
      utilityNavigation={UTILITY_NAVIGATION}
    >
      {children}
    </WorkspaceShell>
  );
}
