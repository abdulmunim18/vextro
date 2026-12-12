// Stores whose review text VEXTRO reads: PriceOye's own reviews, the Judge.me
// reviews on Friends Home's and Jalal's product pages, and Daraz's reviews
// (read through the proxy pool since 10 Dec 2026). Daraz is last so its box,
// which also lists each seller's Daraz rating, comes after the others.
export const REVIEW_PLATFORM_CODES = ["priceoye", "friendshome", "jalal", "daraz"];

const LEVELS = ["low", "medium", "high"];

// One store's reviews box, built from that store's own reviews page and
// review-analysis summary (both requested with platform_code). The counts
// are the API's totals for the store, not a count of the reviews loaded, so
// a store with hundreds of reviews is described fully even though only the
// newest page is shown.
export function summariseStoreReviews(reviewsData, analysisData) {
  const items = reviewsData?.items ?? [];
  const analysed = analysisData?.reviews ?? [];
  const suspicionById = new Map(analysed.map((item) => [item.review_id, item]));

  const distribution = { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 };
  Object.entries(reviewsData?.rating_distribution ?? {}).forEach(([star, count]) => {
    if (star in distribution) {
      distribution[star] = Number(count) || 0;
    }
  });

  const counts = Object.fromEntries(
    LEVELS.map((level) => [level, Number(analysisData?.[level]) || 0]),
  );
  const analyzed = Number(analysisData?.analyzed_reviews) || 0;
  const averageScore = analysisData?.average_suspicion_score;

  return {
    // Most suspicious first, so the reviews worth a second look are on top.
    reviews: items
      .map((review) => ({ ...review, suspicion: suspicionById.get(review.id) ?? null }))
      .sort(
        (left, right) =>
          (right.suspicion?.suspicion_score ?? -1) - (left.suspicion?.suspicion_score ?? -1),
      ),
    total: Number(reviewsData?.total) || 0,
    averageRating:
      reviewsData?.average_rating === null || reviewsData?.average_rating === undefined
        ? null
        : Number(reviewsData.average_rating),
    distribution,
    analyzed,
    low: counts.low,
    medium: counts.medium,
    high: counts.high,
    averageSuspicion:
      analyzed > 0 && averageScore !== null && averageScore !== undefined
        ? Number(averageScore)
        : null,
  };
}
