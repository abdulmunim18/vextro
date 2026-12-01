import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import MainLayout from "../layouts/MainLayout";
import RouteLoadingState from "../components/RouteLoadingState";
import GuestRoute from "./GuestRoute";
import ProtectedRoute from "./ProtectedRoute";

const AdminPage = lazy(() => import("../pages/AdminPage"));
const AboutPage = lazy(() => import("../pages/AboutPage"));
const AssistantPage = lazy(() => import("../pages/AssistantPage"));
const ComparisonPage = lazy(() => import("../pages/ComparisonPage"));
const ContactPage = lazy(() => import("../pages/ContactPage"));
const DashboardPage = lazy(() => import("../pages/DashboardPage"));
const HomePage = lazy(() => import("../pages/HomePage"));
const ForgotPasswordPage = lazy(() => import("../pages/ForgotPasswordPage"));
const HowItWorksPage = lazy(() => import("../pages/HowItWorksPage"));
const LoginPage = lazy(() => import("../pages/LoginPage"));
const NotFoundPage = lazy(() => import("../pages/NotFoundPage"));
const PriceAlertsPage = lazy(() => import("../pages/PriceAlertsPage"));
const PriceTrendsPage = lazy(() => import("../pages/PriceTrendsPage"));
const TrackedProductsPage = lazy(() => import("../pages/TrackedProductsPage"));
const MarketplacesPage = lazy(() => import("../pages/MarketplacesPage"));
const ConsumerReportsPage = lazy(() => import("../pages/ConsumerReportsPage"));
const ConsumerSettingsPage = lazy(() => import("../pages/ConsumerSettingsPage"));
const RecommendationsPage = lazy(() => import("../pages/RecommendationsPage"));
const PriceAlertsInfoPage = lazy(() => import("../pages/PriceAlertsInfoPage"));
const PrivacyPage = lazy(() => import("../pages/PrivacyPage"));
const ProductDetailPage = lazy(() => import("../pages/ProductDetailPage"));
const ProductsPage = lazy(() => import("../pages/ProductsPage"));
const RegisterPage = lazy(() => import("../pages/RegisterPage"));
const ResetPasswordPage = lazy(() => import("../pages/ResetPasswordPage"));
const VerifyEmailPage = lazy(() => import("../pages/VerifyEmailPage"));
const OAuthCallbackPage = lazy(() => import("../pages/OAuthCallbackPage"));
const ForBusinessesPage = lazy(() => import("../pages/ForBusinessesPage"));
const SMEPage = lazy(() => import("../pages/SMEPage"));
const SMEOverviewPage = lazy(() => import("../pages/SMEOverviewPage"));
const SMEInventoryPage = lazy(() => import("../pages/SMEInventoryPage"));
const SMECompetitorsPage = lazy(() => import("../pages/SMECompetitorsPage"));
const SMEForecastPage = lazy(() => import("../pages/SMEForecastPage"));
const SMEPricingAdvisorPage = lazy(() => import("../pages/SMEPricingAdvisorPage"));
const SMEReportsPage = lazy(() => import("../pages/SMEReportsPage"));
const SMEAlertsPage = lazy(() => import("../pages/SMEAlertsPage"));
const SMETopProductsPage = lazy(() => import("../pages/SMETopProductsPage"));
const SMEIntegrationsPage = lazy(() => import("../pages/SMEIntegrationsPage"));
const SMESettingsPage = lazy(() => import("../pages/SMESettingsPage"));
const SMEHelpPage = lazy(() => import("../pages/SMEHelpPage"));
const TermsPage = lazy(() => import("../pages/TermsPage"));
const SupportPage = lazy(() => import("../pages/SupportPage"));
const UnauthorizedPage = lazy(() => import("../pages/UnauthorizedPage"));

function AppRoutes() {
  return (
    <Suspense fallback={<RouteLoadingState message="Loading VEXTRO..." />}>
    <Routes>
      <Route element={<MainLayout />}>
        {/* Public routes */}
        <Route index element={<HomePage />} />

        <Route
          path="products"
          element={<ProductsPage />}
        />

        <Route
          path="products/:productId"
          element={<ProductDetailPage />}
        />
        <Route
          path="compare"
          element={<ComparisonPage />}
        />
        <Route path="about" element={<AboutPage />} />
        <Route path="how-it-works" element={<HowItWorksPage />} />
        <Route path="for-businesses" element={<ForBusinessesPage />} />
        <Route path="privacy" element={<PrivacyPage />} />
        <Route path="terms" element={<TermsPage />} />
        <Route path="price-alerts" element={<PriceAlertsInfoPage />} />
        <Route path="support" element={<SupportPage />} />
        <Route path="contact" element={<ContactPage />} />

        {/* Guest-only routes */}
        <Route element={<GuestRoute />}>
          <Route
            path="login"
            element={<LoginPage />}
          />

          <Route
            path="register"
            element={<RegisterPage />}
          />
          <Route path="verify-email" element={<VerifyEmailPage />} />
          <Route path="forgot-password" element={<ForgotPasswordPage />} />
          <Route path="reset-password" element={<ResetPasswordPage />} />
        </Route>

        <Route path="oauth/callback" element={<OAuthCallbackPage />} />

        {/* Consumer, SME and Admin routes */}
        <Route
          element={
            <ProtectedRoute
              allowedRoles={[
                "consumer",
                "sme",
                "admin",
              ]}
            />
          }
        >
          <Route
            path="dashboard"
            element={<DashboardPage />}
          />
        </Route>

        {/* Consumer-only routes */}
        <Route
          element={
            <ProtectedRoute
              allowedRoles={["consumer"]}
            />
          }
        >
          <Route
            path="alerts"
            element={<PriceAlertsPage />}
          />
          <Route
            path="recommendations"
            element={<RecommendationsPage />}
          />
          <Route
            path="assistant"
            element={<AssistantPage />}
          />
          <Route path="price-trends" element={<PriceTrendsPage />} />
          <Route path="tracked-products" element={<TrackedProductsPage />} />
          <Route
            path="watchlist"
            element={<TrackedProductsPage watchlistOnly />}
          />
          <Route path="marketplaces" element={<MarketplacesPage />} />
          <Route path="reports" element={<ConsumerReportsPage />} />
          <Route path="settings" element={<ConsumerSettingsPage />} />
        </Route>

        {/* SME-only routes */}
        <Route
          element={
            <ProtectedRoute
              allowedRoles={["sme"]}
            />
          }
        >
          <Route
            path="sme"
            element={<SMEPage />}
          >
            <Route index element={<SMEOverviewPage />} />
            <Route path="inventory" element={<SMEInventoryPage />} />
            <Route path="competitors" element={<SMECompetitorsPage />} />
            <Route path="demand-forecast" element={<SMEForecastPage />} />
            <Route path="pricing-advisor" element={<SMEPricingAdvisorPage />} />
            <Route path="reports" element={<SMEReportsPage />} />
            <Route path="alerts" element={<SMEAlertsPage />} />
            <Route path="top-products" element={<SMETopProductsPage />} />
            <Route path="integrations" element={<SMEIntegrationsPage />} />
            <Route path="settings" element={<SMESettingsPage />} />
            <Route path="help" element={<SMEHelpPage />} />
          </Route>
        </Route>

        {/* Admin-only routes */}
        <Route
          element={
            <ProtectedRoute
              allowedRoles={["admin"]}
            />
          }
        >
          <Route
            path="admin"
            element={<AdminPage />}
          />
        </Route>

        {/* Error routes */}
        <Route
          path="forbidden"
          element={<UnauthorizedPage />}
        />

        <Route
          path="*"
          element={<NotFoundPage />}
        />
      </Route>
    </Routes>
    </Suspense>
  );
}

export default AppRoutes;
