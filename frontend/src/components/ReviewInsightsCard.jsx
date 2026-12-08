import { useEffect, useState } from "react";

import { getProductReviewInsights } from "../services/catalogService";
import { getApiErrorMessage } from "../utils/apiError";

const ASPECT_LABELS = [
  ["quality", "Quality"],
  ["shipping", "Shipping"],
  ["durability", "Durability"],
];

function titleCase(value) {
  if (!value) {
    return "Not available";
  }
  return value.replaceAll("_", " ");
}

function ShareBar({ label, value }) {
  return (
    <div>
      <div className="flex items-center justify-between text-xs font-bold text-vextro-muted">
        <span>{label}</span>
        <span>{value}%</span>
      </div>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100">
        <div
          className="h-full rounded-full bg-vextro-primary"
          style={{ width: `${value}%` }}
        />
      </div>
    </div>
  );
}

function ReviewInsightsCard({ productId }) {
  const [insight, setInsight] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState("");

  useEffect(() => {
    let ignore = false;

    async function loadInsights() {
      setIsLoading(true);
      setErrorMessage("");
      try {
        const response = await getProductReviewInsights(productId);
        if (!ignore) {
          setInsight(response);
        }
      } catch (error) {
        if (!ignore) {
          setInsight(null);
          setErrorMessage(
            getApiErrorMessage(
              error,
              "Review insights could not be loaded.",
            ),
          );
        }
      } finally {
        if (!ignore) {
          setIsLoading(false);
        }
      }
    }

    loadInsights();
    return () => {
      ignore = true;
    };
  }, [productId]);

  const analysis = insight?.insight;
  const percentages = analysis?.percentages;
  const sentimentModel = analysis?.models?.sentiment?.label;

  return (
    <section
      id="review-insights"
      className="mt-10 scroll-mt-32 rounded-3xl border border-vextro-border bg-white p-6 shadow-sm sm:p-9"
    >
      <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
        Review insights
      </span>
      <h2 className="mt-3 text-3xl font-black tracking-tight text-vextro-ink">
        Sentiment, aspects, and summary
      </h2>
      <p className="mt-3 max-w-2xl text-sm leading-7 text-vextro-muted">
        Calculated from the review text already stored for this product.
        Star ratings stay on the review list below.
      </p>

      {isLoading ? (
        <p className="mt-6 text-sm font-semibold text-vextro-muted">
          Reading the stored reviews...
        </p>
      ) : null}

      {errorMessage ? (
        <p className="mt-6 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm leading-6 text-red-700">
          {errorMessage}
        </p>
      ) : null}

      {!isLoading && insight && insight.status !== "available" ? (
        <p className="mt-6 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-800">
          {insight.message}
        </p>
      ) : null}

      {analysis && percentages ? (
        <div className="mt-8 grid gap-6 lg:grid-cols-[0.8fr_1.2fr]">
          <div className="rounded-2xl bg-vextro-canvas p-5">
            <span className="text-[10px] font-black uppercase tracking-wide text-vextro-muted">
              Overall
            </span>
            <strong className="mt-2 block text-2xl font-black capitalize text-vextro-ink">
              {titleCase(analysis.overall_sentiment)}
            </strong>
            <p className="mt-2 text-xs text-vextro-muted">
              {insight.review_count} stored reviews
            </p>
            <div className="mt-5 space-y-3">
              <ShareBar label="Positive" value={percentages.positive} />
              <ShareBar label="Neutral" value={percentages.neutral} />
              <ShareBar label="Negative" value={percentages.negative} />
            </div>
          </div>
          <div>
            <div className="grid gap-3 sm:grid-cols-3">
              {ASPECT_LABELS.map(([key, label]) => {
                const detail = analysis.aspects_detail?.[key];
                return (
                  <div
                    className="rounded-2xl border border-vextro-border p-4"
                    key={key}
                  >
                    <span className="text-[10px] font-black uppercase tracking-wide text-vextro-muted">
                      {label}
                    </span>
                    <strong className="mt-2 block text-sm font-black capitalize text-vextro-ink">
                      {titleCase(analysis.aspects?.[key])}
                    </strong>
                    {detail?.support ? (
                      <>
                        <p className="mt-1 text-xs text-vextro-muted">
                          Mentioned in {detail.support}{" "}
                          {detail.support === 1 ? "review" : "reviews"}
                          {detail.counts
                            ? ` · ${detail.counts.positive} positive, ${detail.counts.negative} negative`
                            : ""}
                        </p>
                        <p className="mt-2 line-clamp-3 text-xs italic leading-5 text-vextro-muted">
                          “{detail.evidence?.[0]}”
                        </p>
                      </>
                    ) : null}
                  </div>
                );
              })}
            </div>
            <p className="mt-5 text-sm leading-7 text-vextro-ink">
              {analysis.summary}
            </p>
            <p className="mt-3 text-xs text-vextro-muted">
              {analysis.summary_source === "abstractive"
                ? "Summary written by DistilBART from these reviews."
                : "Summary made of sentences from the reviews."}
              {sentimentModel ? ` Sentiment model: ${sentimentModel}.` : ""}
            </p>
          </div>
        </div>
      ) : null}
    </section>
  );
}

export default ReviewInsightsCard;
