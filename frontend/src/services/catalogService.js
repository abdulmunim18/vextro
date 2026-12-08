import apiClient from "../api/httpClient";

export async function getCategories() {
  const response = await apiClient.get("/categories");
  return response.data;
}

export async function getBrands() {
  const response = await apiClient.get("/brands");
  return response.data;
}

export async function getPlatforms() {
  const response = await apiClient.get("/platforms");
  return response.data;
}

export async function getProducts(params = {}) {
  const response = await apiClient.get("/products", {
    params,
  });

  return response.data;
}

export async function getProductById(productId) {
  const response = await apiClient.get(
    `/products/${productId}`,
  );

  return response.data;
}

export async function getProductListings(productId) {
  const response = await apiClient.get(
    `/products/${productId}/listings`,
  );

  return response.data;
}
// Asks VEXTRO to re-read this product's marketplace pages when its offers
// have not been confirmed recently. Returns at once; `refreshing` says
// whether a refresh is under way and `retry_after_seconds` when to read
// the offers again.
export async function refreshProductOffers(productId) {
  const response = await apiClient.post(
    `/products/${productId}/refresh`,
  );

  return response.data;
}

export async function getProductPriceHistory(
  productId,
  params = {},
) {
  const response = await apiClient.get(
    `/products/${productId}/price-history`,
    {
      params,
    },
  );

  return response.data;
}
export async function getProductComparison(productIds) {
  const params = new URLSearchParams();

  productIds.forEach((productId) => {
    params.append("product_ids", String(productId));
  });

  const response = await apiClient.get(
    "/products/compare",
    {
      params,
    },
  );

  return response.data;
}

export async function getProductPriceForecast(productId) {
  const response = await apiClient.get(
    `/products/${productId}/forecast`,
  );

  return response.data;
}
export async function getProductPriceInsights(productId) {
  const response = await apiClient.get(
    `/products/${productId}/price-insights`,
  );

  return response.data;
}

export async function getProductBuyGuidance(productId) {
  const response = await apiClient.get(
    `/products/${productId}/buy-guidance`,
  );

  return response.data;
}

export async function getPersonalizedProductBuyGuidance(
  productId,
) {
  const response = await apiClient.get(
    `/products/${productId}/personalized-buy-guidance`,
  );

  return response.data;
}

export async function getProductReviewInsights(productId) {
  const response = await apiClient.get(
    `/products/${productId}/review-insights`,
    { timeout: 120000 },
  );
  return response.data;
}

export async function getProductReviews(productId, params = {}) {
  const response = await apiClient.get(
    `/products/${productId}/reviews`,
    { params },
  );
  return response.data;
}

// Ratings and visitor posts from guide sites (WhatMobile), each post
// already sorted by VEXTRO into an opinion, a question or a sale advert.
export async function getProductCommunityOpinions(productId) {
  const response = await apiClient.get(
    `/products/${productId}/community-opinions`,
  );
  return response.data;
}

// Trust indicators for the seller behind one offer, derived from that
// seller's analysed reviews. Read-only: nothing is recalculated here.
export async function getListingSellerTrust(productId, listingId) {
  const response = await apiClient.get(
    `/products/${productId}/listings/${listingId}/seller-trust`,
  );
  return response.data;
}

// Store Trust Index for every active store: a VEXTRO estimate built from
// customer ratings, review-risk results and how recently VEXTRO checked the
// store. Not the store's own rating.
export async function getStoreTrust() {
  const response = await apiClient.get("/stores/trust");
  return response.data;
}

export async function getProductReviewAnalysis(
  productId,
  params = {},
) {
  const response = await apiClient.get(
    `/products/${productId}/review-analysis`,
    { params },
  );
  return response.data;
}
