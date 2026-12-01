import { useLocation, useNavigate } from "react-router-dom";

import ProductSearchBox from "./ProductSearchBox";
import WorkspaceShell from "./WorkspaceShell";

const NAVIGATION = [
  { name: "Dashboard", to: "/dashboard", icon: "overview" },
  { name: "Tracked Products", to: "/tracked-products", icon: "bag" },
  { name: "Price Alerts", to: "/alerts", icon: "bell" },
  { name: "Price Trends", to: "/price-trends", icon: "trend" },
  { name: "Comparisons", to: "/compare", icon: "swap" },
  { name: "Market Insights", to: "/recommendations", icon: "pie" },
  { name: "Platforms", to: "/marketplaces", icon: "store" },
  { name: "Watchlist", to: "/watchlist", icon: "star" },
  { name: "Reports", to: "/reports", icon: "file" },
  // Not in the design, but these existing pages need a way in.
  { name: "Product Search", to: "/products", icon: "search" },
  { name: "AI Assistant", to: "/assistant", icon: "sparkle" },
];

const UTILITY_NAVIGATION = [
  { name: "Settings", to: "/settings", icon: "gear" },
  { name: "Help & Support", to: "/support", icon: "help" },
];

// Older pages, which take their colors from the workspace theme.
const THEMED_PAGES = ["/recommendations", "/assistant", "/compare", "/support"];

export default function ConsumerWorkspace({
  children,
  user,
  onLogout,
  isLoggingOut,
}) {
  const navigate = useNavigate();
  const { key, pathname } = useLocation();

  return (
    <WorkspaceShell
      isLoggingOut={isLoggingOut}
      label="consumer"
      navigation={NAVIGATION}
      notificationsPath="/alerts"
      onLogout={onLogout}
      role="Consumer"
      search={
        <ProductSearchBox
          className="order-last w-full min-w-0 md:order-none md:w-auto md:max-w-[700px] md:flex-1"
          key={key}
          label="Search products"
          onChoose={(product) => navigate(`/products/${product.id}`)}
          onSubmit={(query) =>
            navigate(
              query ? `/products?q=${encodeURIComponent(query)}` : "/products",
            )
          }
          placeholder="Search products, brands or categories on Daraz, PriceOye..."
          shortcut
        />
      }
      settingsPath="/settings"
      upgradeText="Get deeper analytics, advanced alerts & export reports."
      user={user}
      utilityNavigation={UTILITY_NAVIGATION}
    >
      {/* One wrapper for every page, so moving between them keeps state. */}
      <div className={THEMED_PAGES.includes(pathname) ? "sme-panels" : ""}>
        {children}
      </div>
    </WorkspaceShell>
  );
}
