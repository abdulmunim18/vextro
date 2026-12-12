import { formatDate } from "../utils/productDisplay";

const REVIEWS_PER_PLATFORM_BOX = 6;

const SUSPICION_STYLES = {
  low: {
    text: "text-emerald-700",
    bg: "bg-emerald-50",
    border: "border-emerald-200",
    dot: "bg-emerald-500",
    label: "Low suspicion",
  },
  medium: {
    text: "text-amber-700",
    bg: "bg-amber-50",
    border: "border-amber-200",
    dot: "bg-amber-500",
    label: "Medium suspicion",
  },
  high: {
    text: "text-red-700",
    bg: "bg-red-50",
    border: "border-red-200",
    dot: "bg-red-500",
    label: "High suspicion",
  },
};

export function StarRating({ value }) {
  const rounded = Math.round(value ?? 0);

  return (
    <span className="inline-flex items-center gap-0.5 text-amber-500">
      {[1, 2, 3, 4, 5].map((star) => (
        <span
          key={star}
          className={
            star <= rounded ? "text-amber-500" : "text-slate-300"
          }
          aria-hidden="true"
        >
          ★
        </span>
      ))}
    </span>
  );
}

function dominantLevel(low, medium, high) {
  if (high >= medium && high >= low) return "high";
  if (medium >= low) return "medium";
  return "low";
}

// The reviews VEXTRO read from one store: how its review-risk engine scored
// them, and the reviews themselves. Shared by every store's box, Daraz's too.
function ReviewEvidence({ label, group }) {
  const { reviews, total, analyzed, low, medium, high, averageSuspicion } =
    group;

  const trustLevel = analyzed > 0
    ? dominantLevel(low, medium, high)
    : null;
  const trustStyle = trustLevel ? SUSPICION_STYLES[trustLevel] : null;
  const shown = reviews.slice(0, REVIEWS_PER_PLATFORM_BOX);
  const more = total - shown.length;

  return (
    <>
      {trustStyle ? (
        <div
          className={`mt-5 rounded-2xl border p-3 ${trustStyle.text} ${trustStyle.bg} ${trustStyle.border}`}
        >
          <div className="flex items-center gap-2 text-[10px] font-black uppercase tracking-[0.14em]">
            <span
              className={`inline-block size-2 rounded-full ${trustStyle.dot}`}
            />
            {trustStyle.label} · {analyzed} of {total} analysed
          </div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] font-bold">
            <span>Low {low}</span>
            <span>Med {medium}</span>
            <span>High {high}</span>
            {averageSuspicion !== null ? (
              <span>Avg score {averageSuspicion.toFixed(1)}</span>
            ) : null}
          </div>
        </div>
      ) : (
        <div className="mt-5 rounded-2xl border border-slate-200 bg-slate-50 p-3 text-[11px] font-bold text-slate-500">
          Review-risk analysis has not run for this platform yet.
        </div>
      )}

      <div className="mt-5 space-y-3">
        {shown.map((review) => (
          <article
            className="rounded-2xl border border-vextro-border bg-vextro-canvas p-4"
            key={review.id}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <strong className="block truncate text-xs font-black text-vextro-ink">
                  {review.reviewer_display_name || "Anonymous buyer"}
                </strong>
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <StarRating value={review.rating} />
                  {review.verified_purchase ? (
                    <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[9px] font-black uppercase tracking-wide text-emerald-700">
                      Verified
                    </span>
                  ) : null}
                  {review.suspicion ? (
                    <span className={`rounded-full px-2 py-0.5 text-[9px] font-black uppercase tracking-wide ${SUSPICION_STYLES[review.suspicion.suspicion_level].bg} ${SUSPICION_STYLES[review.suspicion.suspicion_level].text}`}>
                      {review.suspicion.suspicion_level} suspicion {review.suspicion.suspicion_score}
                    </span>
                  ) : null}
                </div>
              </div>
              <span className="text-[10px] font-bold text-vextro-muted">
                {formatDate(review.reviewed_at)}
              </span>
            </div>
            {review.review_text ? (
              <p className="mt-3 line-clamp-4 text-xs leading-6 text-vextro-ink">
                {review.review_text}
              </p>
            ) : (
              <p className="mt-3 text-[11px] italic text-vextro-muted">
                (Reviewer left only a rating.)
              </p>
            )}
          </article>
        ))}

        {more > 0 ? (
          <p className="text-center text-[10px] font-bold text-vextro-muted">
            + {more.toLocaleString()} more {label}{" "}
            {more === 1 ? "review" : "reviews"}
          </p>
        ) : null}
      </div>
    </>
  );
}

export default ReviewEvidence;
