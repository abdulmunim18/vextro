import { describe, expect, it } from "vitest";

import { REVIEW_PLATFORM_CODES, summariseStoreReviews } from "./reviewGroups";

const reviewsPage = {
  total: 180,
  average_rating: 4.96,
  rating_distribution: { 1: 1, 2: 0, 3: 0, 4: 4, 5: 175 },
  items: [
    { id: 1, platform_code: "daraz", rating: 5 },
    { id: 2, platform_code: "daraz", rating: 5 },
    { id: 3, platform_code: "daraz", rating: 1 },
  ],
};

const analysisPage = {
  analyzed_reviews: 180,
  low: 176,
  medium: 4,
  high: 0,
  average_suspicion_score: 3.25,
  reviews: [
    { review_id: 1, suspicion_level: "low", suspicion_score: 2 },
    { review_id: 3, suspicion_level: "medium", suspicion_score: 40 },
  ],
};

describe("summariseStoreReviews", () => {
  it("uses the store's totals from the API, not the reviews loaded", () => {
    const group = summariseStoreReviews(reviewsPage, analysisPage);

    expect(group.total).toBe(180);
    expect(group.averageRating).toBe(4.96);
    expect(group.distribution).toEqual({ 1: 1, 2: 0, 3: 0, 4: 4, 5: 175 });
    expect(group.analyzed).toBe(180);
    expect([group.low, group.medium, group.high]).toEqual([176, 4, 0]);
    expect(group.averageSuspicion).toBe(3.25);
  });

  it("puts the most suspicious reviews first and keeps unscored ones", () => {
    const group = summariseStoreReviews(reviewsPage, analysisPage);

    expect(group.reviews.map((review) => review.id)).toEqual([3, 1, 2]);
    expect(group.reviews[0].suspicion.suspicion_level).toBe("medium");
    expect(group.reviews[2].suspicion).toBeNull();
  });

  it("describes a store without reviews or without analysis", () => {
    const empty = summariseStoreReviews(
      { total: 0, average_rating: null, rating_distribution: {}, items: [] },
      null,
    );

    expect(empty.total).toBe(0);
    expect(empty.averageRating).toBeNull();
    expect(empty.analyzed).toBe(0);
    expect(empty.averageSuspicion).toBeNull();
    expect(empty.distribution).toEqual({ 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 });

    const unanalysed = summariseStoreReviews(reviewsPage, null);
    expect(unanalysed.total).toBe(180);
    expect(unanalysed.reviews.every((review) => review.suspicion === null)).toBe(true);
  });

  it("reads Daraz's review text like the other stores", () => {
    expect(REVIEW_PLATFORM_CODES).toContain("daraz");
  });
});
