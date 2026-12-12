import apiClient from "../api/httpClient";

export async function recordUserEvent({ eventType, productId, searchQuery }) {
  const response = await apiClient.post("/recommendations/events", {
    event_type: eventType,
    ...(productId ? { product_id: Number(productId) } : {}),
    ...(searchQuery ? { search_query: searchQuery.slice(0, 200) } : {}),
  });
  return response.data;
}

export async function eraseActivityHistory() {
  const response = await apiClient.delete("/recommendations/events");
  return response.data;
}

export async function getRecommendations({
  limit = 5,
  search = "",
  budgetMin = "",
  budgetMax = "",
  categories = [],
  brands = [],
} = {}) {
  const params = new URLSearchParams();
  params.set("limit", String(limit));
  if (search.trim()) {
    params.set("search", search.trim());
  }
  if (budgetMin !== "") {
    params.set("budget_min", String(budgetMin));
  }
  if (budgetMax !== "") {
    params.set("budget_max", String(budgetMax));
  }
  categories.forEach((category) => {
    if (category) {
      params.append("category", category);
    }
  });
  brands.forEach((brand) => {
    if (brand) {
      params.append("brand", brand);
    }
  });

  const response = await apiClient.get(
    `/recommendations?${params.toString()}`,
    { timeout: 60000 },
  );
  return response.data;
}
