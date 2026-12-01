import apiClient from "../api/httpClient";

export async function getWatchlist() {
  const response = await apiClient.get("/watchlist");
  return response.data;
}

export async function addToWatchlist(productId) {
  const response = await apiClient.post(`/watchlist/${productId}`);
  return response.data;
}

export async function removeFromWatchlist(productId) {
  await apiClient.delete(`/watchlist/${productId}`);
}
