import apiClient from "../api/httpClient";

// FastAPI reads a repeated query parameter as a list.
async function read(path, params = {}) {
  const query = new URLSearchParams();

  Object.entries(params).forEach(([key, value]) => {
    if (Array.isArray(value)) {
      value.forEach((item) => query.append(key, item));
    } else if (value !== null && value !== undefined && value !== "") {
      query.append(key, value);
    }
  });

  const response = await apiClient.get(path, { params: query });
  return response.data;
}

export const getConsumerDashboard = (params) =>
  read("/consumer/dashboard", params);

export const getPriceDrops = (params) => read("/consumer/price-drops", params);

export const getTrackedProducts = (params) =>
  read("/consumer/tracked-products", params);

export const getConsumerAlerts = () => read("/consumer/price-alerts");

export const getPriceTrend = (productId, params) =>
  read(`/products/${productId}/price-trend`, params);

export const getMarketplaceOverview = () => read("/marketplaces/overview");

export const searchProducts = (params) => read("/products", params);
