import apiClient from "../api/httpClient";

// FastAPI reads a repeated query parameter as a list.
async function read(organizationId, path, params = {}, config = {}) {
  const query = new URLSearchParams();

  Object.entries(params).forEach(([key, value]) => {
    if (Array.isArray(value)) {
      value.forEach((item) => query.append(key, item));
    } else if (value !== null && value !== undefined && value !== "") {
      query.append(key, value);
    }
  });

  const response = await apiClient.get(
    `/sme/organizations/${organizationId}/${path}`,
    { params: query, ...config },
  );

  return response.data;
}

// The first forecast loads the saved model configuration.
const FORECAST_REQUEST = { timeout: 60000 };

export const getDashboard = (organizationId, params) =>
  read(organizationId, "dashboard", params);

export const getTopProducts = (organizationId, params) =>
  read(organizationId, "top-products", params);

export const getSmeAlerts = (organizationId, params) =>
  read(organizationId, "alerts", params);

export const getDemandForecast = (organizationId, params) =>
  read(organizationId, "demand-forecast", params, FORECAST_REQUEST);

export const getReorderRecommendations = (organizationId, params) =>
  read(organizationId, "reorder-recommendations", params, FORECAST_REQUEST);

export const getPricingOverview = (organizationId, params) =>
  read(organizationId, "pricing-overview", params);

export const getCompetitorMovements = (organizationId, params) =>
  read(organizationId, "competitor-movements", params);

export const getPriceMovement = (organizationId, productId, params) =>
  read(organizationId, `products/${productId}/price-movement`, params);

export const searchWorkspace = (organizationId, query) =>
  read(organizationId, "search", { q: query });
