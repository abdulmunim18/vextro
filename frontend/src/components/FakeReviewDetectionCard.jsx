import { useEffect, useState } from "react";

import {
  getProductReviewAnalysis,
  getProductReviews,
} from "../services/catalogService";
import { getApiErrorMessage } from "../utils/apiError";

const LEVEL_STYLES = {
  high: "border-red-200 bg-red-50 text-red-800",
  medium: "border-amber-200 bg-amber-50 text-amber-800",
  low: "border-emerald-200 bg-emerald-50 text-emerald-800",
};

function Count({ label, value, tone }) {
  return (
    <div className={`rounded-2xl border p-4 ${LEVEL_STYLES[tone]}`}>
      <span className="text-[10px] font-black uppercase tracking-wide">
        {label}
      </span>
      <strong className="mt-2 block text-3xl font-black">{value}</strong>
    </div>
  );
}

function FakeReviewDetectionCard({ productId }) {
  const [analysis, setAnalysis] = useState(null);
  const [reviewText, setReviewText] = useState({});
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState("");

  useEffect(() => {
    let ignore = false;

    async function loadDetection() {
      setIsLoading(true);
      setErrorMessage("");
      try {
        const [analysisResponse, reviewResponse] = await Promise.all([
          getProductReviewAnalysis(productId, { page: 1, page_size: 100 }),
          getProductReviews(productId, { page: 1, page_size: 100 }),
        ]);
        if (ignore) {
          return;
        }
        const textById = {};
        (reviewResponse?.items || []).forEach((review) => {
          textById[review.id] = review;
        });
        setAnalysis(analysisResponse);
        setReviewText(textById);
      } catch (error) {
        if (!ignore) {
          setAnalysis(null);
          setErrorMessage(
            getApiErrorMessage(error, "Fake-review detection could not be loaded."),
          );
        }
      } finally {
        if (!ignore) {
          setIsLoading(false);
        }
      }
    }

    loadDetection();
    return () => {
      ignore = true;
    };
  }, [productId]);

  const flagged = (analysis?.reviews || [])
    .filter((review) => review.suspicion_level !== "low")
    .sort((first, second) => second.suspicion_score - first.suspicion_score);

  return (
    <section
      id="fake-review-detection"
      className="mt-10 scroll-mt-32 rounded-3xl border border-vextro-border bg-white p-6 shadow-sm sm:p-9"
    >
      <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
        Fake review detection
      </span>
      <h2 className="mt-3 text-3xl font-black tracking-tight text-vextro-ink">
        Reviews the risk check flagged
      </h2>
      <p className="mt-3 max-w-2xl text-sm leading-7 text-vextro-muted">
        Each stored review is scored by a trained text model that spots
        generated or templated wording (reviews of 13+ words), plus checks for
        copied text, review bursts and the same reviewer across listings. A
        high score is evidence to inspect. It is not proof that the review is
        fake.
      </p>

      {isLoading ? (
        <p className="mt-6 text-sm font-semibold text-vextro-muted">
          Scoring the stored reviews...
        </p>
      ) : null}

      {errorMessage ? (
        <p className="mt-6 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm leading-6 text-red-700">
          {errorMessage}
        </p>
      ) : null}

      {!isLoading && analysis && analysis.analyzed_reviews === 0 ? (
        <p className="mt-6 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-800">
          This product has {analysis.total_reviews} stored reviews, and none
          have been scored yet.
        </p>
      ) : null}

      {analysis && analysis.analyzed_reviews > 0 ? (
        <>
          <div className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Count label="High suspicion" value={analysis.high} tone="high" />
            <Count label="Medium suspicion" value={analysis.medium} tone="medium" />
            <Count label="Low suspicion" value={analysis.low} tone="low" />
            <Count
              label="Exact copies"
              value={analysis.exact_duplicate_count}
              tone={analysis.exact_duplicate_count > 0 ? "high" : "low"}
            />
          </div>
          <p className="mt-4 text-xs font-bold text-vextro-muted">
            {analysis.analysis_version} · average score{" "}
            {analysis.average_suspicion_score ?? "0"} / 100 ·{" "}
            {analysis.analyzed_reviews} of {analysis.total_reviews} reviews scored
          </p>

          {flagged.length === 0 ? (
            <p className="mt-6 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm leading-6 text-emerald-800">
              No review on this product crossed the medium or high threshold.
            </p>
          ) : (
            <div className="mt-6 space-y-3">
              {flagged.slice(0, 8).map((review) => {
                const stored = reviewText[review.review_id];
                const tone = LEVEL_STYLES[review.suspicion_level] || LEVEL_STYLES.medium;
                return (
                  <article
                    className={`rounded-2xl border p-4 ${tone}`}
                    key={review.review_id}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <strong className="text-sm font-black capitalize">
                        {review.suspicion_level} suspicion · score {review.suspicion_score}
                      </strong>
                      <span className="text-[11px] font-bold">
                        {stored?.reviewer_display_name || `Review ${review.review_id}`}
                        {stored?.rating ? ` · ${stored.rating}/5` : ""}
                      </span>
                    </div>
                    {stored?.review_text ? (
                      <p className="mt-3 text-sm leading-6">{stored.review_text}</p>
                    ) : null}
                    <ul className="mt-3 space-y-1 text-xs leading-5">
                      {(review.reasons || []).map((reason) => (
                        <li key={reason}>• {reason}</li>
                      ))}
                    </ul>
                  </article>
                );
              })}
            </div>
          )}
        </>
      ) : null}
    </section>
  );
}

export default FakeReviewDetectionCard;
