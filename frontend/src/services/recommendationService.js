import apiClient from "../api/httpClient";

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
