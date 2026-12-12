import { useEffect, useMemo, useState } from "react";

import {
  getProductCommunityOpinions,
  getProductReviewAnalysis,
  getProductReviews,
} from "../services/catalogService";
import CommunitySourceBox from "./CommunitySourceBox";
import ReviewEvidence, { StarRating } from "./ReviewEvidence";
import DarazRatingBox from "./DarazRatingBox";
import { summariseDarazRatings } from "../utils/darazRatings";
import {
  REVIEW_PLATFORM_CODES,
  summariseStoreReviews,
} from "../utils/reviewGroups";

// Each store's reviews are requested on their own (platform_code), so a
// store with hundreds of reviews cannot push another store's off the page.
// 100 is the server's maximum page_size: the newest 100 per store are
// loaded, while the box's counts are the store's totals from the API.
const FETCH_PAGE_SIZE = 100;
const MIN_REVIEWS_FOR_RECOMMENDATION = 3;

const PLATFORM_LABELS = {
  daraz: "Daraz",
  priceoye: "PriceOye",
  friendshome: "Friends Home",
  jalal: "Jalal Electronics",
};

function DistributionBar({ label, count, total }) {
  const percentage = total > 0 ? (count / total) * 100 : 0;

  return (
    <div className="flex items-center gap-2">
      <span className="w-6 text-[10px] font-black text-vextro-muted">
        {label}★
      </span>
      <div className="flex-1 overflow-hidden rounded-full bg-slate-100">
        <div
          className="h-1.5 bg-amber-400"
          style={{ width: `${percentage}%` }}
        />
      </div>
      <span className="w-6 text-right text-[10px] font-bold text-vextro-muted">
        {count}
      </span>
    </div>
  );
}

// What the marketplace itself reports for this product: its star rating and
// how many buyers rated it. VEXTRO reads only the newest reviews of each
// store, so these figures are the fuller picture of what buyers think.
function summariseMarketplaceRatings(listings) {
  const rated = listings.filter(
    (listing) =>
      Number(listing.review_count) > 0 && Number(listing.rating) > 0,
  );

  if (rated.length === 0) {
    return null;
  }

  // A marketplace that sells the product itself repeats one product-wide
  // figure on every colour; separate sellers each have their own buyers.
  const bySeller = new Map();
  rated.forEach((listing) => {
    const key = listing.seller?.id ?? "marketplace";
    const count = Number(listing.review_count);
    const current = bySeller.get(key);

    if (listing.seller?.id == null) {
      if (!current || count > current.count) {
        bySeller.set(key, {
          name: null,
          count,
          rating: Number(listing.rating),
          url: listing.product_url,
        });
      }
      return;
    }

    if (!current) {
      bySeller.set(key, {
        name: listing.seller.name,
        count,
        weighted: Number(listing.rating) * count,
        url: listing.product_url,
        topCount: count,
      });
      return;
    }

    current.count += count;
    current.weighted += Number(listing.rating) * count;
    if (count > current.topCount) {
      current.topCount = count;
      current.url = listing.product_url;
    }
  });

  const sources = [...bySeller.values()]
    .map((source) => ({
      name: source.name,
      count: source.count,
      rating:
        source.weighted !== undefined
          ? source.weighted / source.count
          : source.rating,
      url: source.url,
    }))
    .sort((first, second) => second.count - first.count);

  const count = sources.reduce((sum, source) => sum + source.count, 0);
  const rating =
    sources.reduce(
      (sum, source) => sum + source.rating * source.count,
      0,
    ) / count;

  return { count, rating, sources };
}

function MarketplaceRatingSummary({ label, summary }) {
  if (!summary) {
    return null;
  }

  const namedSources = summary.sources.filter((source) => source.name);

  return (
    <div className="rounded-2xl border border-amber-200 bg-amber-50/60 p-4 text-left">
      <div className="text-[10px] font-black uppercase tracking-[0.14em] text-amber-700">
        Rating on {label}
      </div>
      <div className="mt-2 flex flex-wrap items-end gap-2">
        <strong className="text-3xl font-black text-vextro-ink">
          {summary.rating.toFixed(1)}
        </strong>
        <span className="pb-1 text-xs font-bold text-vextro-muted">
          / 5
        </span>
        <div className="pb-1">
          <StarRating value={summary.rating} />
        </div>
        <span className="pb-1 text-xs font-bold text-vextro-muted">
          from {summary.count.toLocaleString()}{" "}
          {summary.count === 1 ? "buyer" : "buyers"}
        </span>
      </div>

      {namedSources.length > 0 ? (
        <ul className="mt-3 space-y-1.5">
          {namedSources.slice(0, 4).map((source) => (
            <li
              key={source.name}
              className="flex flex-wrap items-center justify-between gap-2 text-xs"
            >
              <span className="font-bold text-vextro-ink">
                {source.name}
              </span>
              <span className="text-vextro-muted">
                ★ {source.rating.toFixed(1)} ·{" "}
                {source.count.toLocaleString()}{" "}
                {source.count === 1 ? "review" : "reviews"}
              </span>
            </li>
          ))}
        </ul>
      ) : null}

      {summary.sources[0]?.url ? (
        <a
          className="mt-3 inline-flex text-xs font-black text-vextro-primary hover:underline"
          href={summary.sources[0].url}
          target="_blank"
          rel="noreferrer"
        >
          Read the reviews on {label} ↗
        </a>
      ) : null}
    </div>
  );
}

function EmptyPlatformCard({ label, marketplace, isListed }) {
  return (
    <div className="flex h-full flex-col rounded-3xl border border-dashed border-slate-300 bg-white p-6">
      <div className="flex items-center justify-between gap-2">
        <span className="rounded-full bg-slate-100 px-3 py-1.5 text-[10px] font-black uppercase tracking-[0.14em] text-vextro-muted">
          {label}
        </span>
      </div>

      {marketplace ? (
        <div className="mt-5">
          <MarketplaceRatingSummary label={label} summary={marketplace} />
          <p className="mt-4 text-xs leading-6 text-vextro-muted">
            VEXTRO shows {label}'s own rating and review count. Open{" "}
            {label} to read what buyers wrote.
          </p>
        </div>
      ) : (
        <div className="mt-6 flex flex-1 flex-col items-center justify-center text-center">
          <span className="text-4xl" aria-hidden="true">
            💬
          </span>
          <h4 className="mt-3 text-base font-black text-vextro-ink">
            {isListed
              ? `No buyer has reviewed this product on ${label} yet`
              : `This product is not listed on ${label}`}
          </h4>
          <p className="mt-2 text-xs leading-6 text-vextro-muted">
            {isListed
              ? `Reviews will appear here as soon as ${label} shows any.`
              : `There are no ${label} reviews to compare.`}
          </p>
        </div>
      )}
    </div>
  );
}

function PlatformReviewBox({ label, group }) {
  const { marketplace, total, averageRating, distribution } = group;

  return (
    <div className="flex h-full flex-col rounded-3xl border border-vextro-border bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="rounded-full bg-blue-50 px-3 py-1.5 text-[10px] font-black uppercase tracking-[0.14em] text-vextro-primary">
          {label}
        </span>
        <span className="rounded-full border border-vextro-border bg-white px-3 py-1 text-[10px] font-black text-vextro-muted">
          {total} {total === 1 ? "review" : "reviews"} read
        </span>
      </div>

      {marketplace && marketplace.count > total ? (
        <div className="mt-4">
          <MarketplaceRatingSummary label={label} summary={marketplace} />
          <p className="mt-3 text-[11px] leading-5 text-vextro-muted">
            Below: the {total === 1 ? "review" : `${total} reviews`}{" "}
            VEXTRO could read from {label}.
          </p>
        </div>
      ) : null}

      <div className="mt-5 flex items-end gap-3">
        <strong className="text-4xl font-black text-vextro-ink">
          {averageRating !== null ? averageRating.toFixed(1) : "-"}
        </strong>
        <span className="pb-1 text-xs font-bold text-vextro-muted">
          / 5
        </span>
        <div className="ml-1 pb-1">
          <StarRating value={averageRating} />
        </div>
      </div>

      <div className="mt-4 space-y-1.5">
        {[5, 4, 3, 2, 1].map((star) => (
          <DistributionBar
            key={star}
            label={star}
            count={distribution[star] ?? 0}
            total={total}
          />
        ))}
      </div>

      <ReviewEvidence label={label} group={group} />
    </div>
  );
}

function TrustRecommendation({ groups }) {
  // We only recommend once we have enough analysed evidence on at least
  // one side. A single review is easy to fake either way; three is a
  // conservative floor that keeps the recommendation trustworthy.
  const eligible = groups.filter(
    (group) => group.analyzed >= MIN_REVIEWS_FOR_RECOMMENDATION,
  );

  if (eligible.length === 0) {
    const rated = groups.filter((group) => group.marketplace);

    return (
      <div className="mt-6 rounded-3xl border border-slate-200 bg-slate-50 p-5">
        <div className="text-[10px] font-black uppercase tracking-[0.14em] text-vextro-muted">
          How buyers rate it on each marketplace
        </div>
        {rated.length > 0 ? (
          <div className="mt-3 grid gap-2 text-xs md:grid-cols-2">
            {rated.map((group) => (
              <div
                key={group.code}
                className="rounded-xl bg-white p-3"
              >
                <div className="font-black text-vextro-ink">
                  {group.label}
                </div>
                <div className="text-vextro-muted">
                  ★ {group.marketplace.rating.toFixed(1)} / 5 from{" "}
                  {group.marketplace.count.toLocaleString()}{" "}
                  {group.marketplace.count === 1 ? "buyer" : "buyers"}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="mt-2 text-sm font-bold text-vextro-ink">
            No buyer has rated this product on any store yet.
          </p>
        )}
        <p className="mt-3 text-xs leading-6 text-vextro-muted">
          VEXTRO names a more trustworthy marketplace only once it has
          read and risk-scored at least {MIN_REVIEWS_FOR_RECOMMENDATION}{" "}
          reviews from one. Until then the ratings above are each
          marketplace's own figures, for you to weigh.
        </p>
      </div>
    );
  }

  if (eligible.length === 1) {
    const only = eligible[0];
    return (
      <div className="mt-6 rounded-3xl border border-emerald-200 bg-emerald-50 p-5">
        <div className="text-[10px] font-black uppercase tracking-[0.14em] text-emerald-700">
          Recommended marketplace
        </div>
        <p className="mt-2 text-sm font-black text-emerald-800">
          🏆 Buy from {only.label} — the only platform with reviewed
          evidence for this product right now.
        </p>
        <p className="mt-1 text-xs leading-6 text-emerald-700">
          {only.total} {only.total === 1 ? "review" : "reviews"},
          average {only.averageRating?.toFixed(1) ?? "-"}/5,{" "}
          {only.analyzed} scored ({only.low} low · {only.medium} med
          · {only.high} high suspicion).
        </p>
      </div>
    );
  }

  // Both platforms have enough analysed reviews. Pick the one with the
  // highest share of low-suspicion reviews; tie-break by review count,
  // then by average rating.
  const scored = eligible
    .map((group) => ({
      ...group,
      lowRatio: group.analyzed > 0 ? group.low / group.analyzed : 0,
    }))
    .sort((a, b) => {
      if (b.lowRatio !== a.lowRatio) return b.lowRatio - a.lowRatio;
      if (b.total !== a.total) return b.total - a.total;
      return (b.averageRating ?? 0) - (a.averageRating ?? 0);
    });

  const [winner, runnerUp] = scored;
  const winnerLowPercent = Math.round(winner.lowRatio * 100);
  const runnerUpLowPercent = Math.round(runnerUp.lowRatio * 100);
  const isDecisive = winnerLowPercent - runnerUpLowPercent >= 10;

  return (
    <div
      className={`mt-6 rounded-3xl border p-5 ${
        isDecisive
          ? "border-emerald-200 bg-emerald-50"
          : "border-amber-200 bg-amber-50"
      }`}
    >
      <div
        className={`text-[10px] font-black uppercase tracking-[0.14em] ${
          isDecisive ? "text-emerald-700" : "text-amber-700"
        }`}
      >
        Which platform can you trust?
      </div>
      <p
        className={`mt-2 text-sm font-black ${
          isDecisive ? "text-emerald-800" : "text-amber-800"
        }`}
      >
        {isDecisive
          ? `🏆 ${winner.label} looks more trustworthy for this product.`
          : `Both platforms show similar review quality — check the details before deciding.`}
      </p>
      <div className="mt-3 grid gap-2 text-xs md:grid-cols-2">
        <div className="rounded-xl bg-white/70 p-3">
          <div className="font-black text-vextro-ink">
            {winner.label}
          </div>
          <div className="text-vextro-muted">
            {winnerLowPercent}% low-suspicion · avg{" "}
            {winner.averageRating?.toFixed(1) ?? "-"}/5 ·{" "}
            {winner.total} reviews
          </div>
        </div>
        <div className="rounded-xl bg-white/70 p-3">
          <div className="font-black text-vextro-ink">
            {runnerUp.label}
          </div>
          <div className="text-vextro-muted">
            {runnerUpLowPercent}% low-suspicion · avg{" "}
            {runnerUp.averageRating?.toFixed(1) ?? "-"}/5 ·{" "}
            {runnerUp.total} reviews
          </div>
        </div>
      </div>
      <p className="mt-3 text-[11px] leading-5 text-vextro-muted">
        Score describes patterns in review text and timing, not proof
        of fraud. Higher rating alone doesn't equal higher trust —
        VEXTRO weighs the reviewed evidence beneath each star.
      </p>
    </div>
  );
}

function ReviewsPanel({ productId, listings = [], platformNames }) {
  // { [platform code]: { reviews, analysis } }, one entry per store.
  const [storeReviews, setStoreReviews] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState(null);
  const [communitySources, setCommunitySources] = useState([]);

  useEffect(() => {
    if (!productId) {
      return undefined;
    }

    let isMounted = true;

    // The guide-site box is an extra; the reviews stand without it.
    getProductCommunityOpinions(productId)
      .then((data) => data?.sources ?? [])
      .catch(() => [])
      .then((sources) => {
        if (isMounted) {
          setCommunitySources(sources);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [productId]);

  useEffect(() => {
    if (!productId) {
      return undefined;
    }

    let isMounted = true;

    async function loadReviews() {
      // Moving into the task keeps the effect body free of a synchronous
      // setState, which React warns about as a cascading render.
      setIsLoading(true);

      try {
        // A store's reviews failing to load fails the section, as before;
        // its analysis failing only hides the suspicion figures.
        const entries = await Promise.all(
          REVIEW_PLATFORM_CODES.map(async (code) => {
            const params = {
              page: 1,
              page_size: FETCH_PAGE_SIZE,
              platform_code: code,
            };
            const [reviews, analysisData] = await Promise.all([
              getProductReviews(productId, params),
              getProductReviewAnalysis(productId, params).catch(() => null),
            ]);
            return [code, { reviews, analysis: analysisData }];
          }),
        );

        if (!isMounted) {
          return;
        }

        setStoreReviews(Object.fromEntries(entries));
        setErrorMessage(null);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setErrorMessage(
          error?.response?.data?.detail?.message ||
            "Reviews could not be loaded right now.",
        );
      } finally {
        if (isMounted) {
          setIsLoading(false);
        }
      }
    }

    const timeoutId = window.setTimeout(loadReviews, 0);

    return () => {
      isMounted = false;
      window.clearTimeout(timeoutId);
    };
  }, [productId]);

  // Daraz's box also lists each seller's Daraz rating, built from the
  // rating and review count Daraz publishes with every offer.
  const darazSummary = useMemo(() => {
    const darazListings = listings.filter(
      (listing) =>
        String(platformNames?.get(listing.platform_id) ?? "").toLowerCase() ===
        "daraz",
    );

    return darazListings.length > 0
      ? summariseDarazRatings(darazListings)
      : null;
  }, [listings, platformNames]);

  const platformGroups = useMemo(
    () =>
      REVIEW_PLATFORM_CODES.map((code) => {
        const platformListings = listings.filter(
          (listing) =>
            String(
              platformNames?.get(listing.platform_id) ?? "",
            ).toLowerCase() === code,
        );
        const marketplace =
          code === "daraz"
            ? darazSummary?.rating
              ? { count: darazSummary.count, rating: darazSummary.rating }
              : null
            : summariseMarketplaceRatings(platformListings);

        return {
          code,
          label: PLATFORM_LABELS[code],
          ...summariseStoreReviews(
            storeReviews?.[code]?.reviews,
            storeReviews?.[code]?.analysis,
          ),
          marketplace,
          isListed: platformListings.length > 0,
        };
      }).filter((group) => group.isListed || group.total > 0),
    [storeReviews, listings, platformNames, darazSummary],
  );

  const boxCount = platformGroups.length + communitySources.length;

  const comparesMarketplaces = platformGroups.length > 1;
  // Counted from the boxes on screen, so a marketplace without a box
  // does not inflate the figure.
  const shownTotal = platformGroups.reduce(
    (sum, group) => sum + group.total,
    0,
  );
  const marketplaceTotal = platformGroups.reduce(
    (sum, group) =>
      sum + Math.max(group.marketplace?.count ?? 0, group.total),
    0,
  );

  if (isLoading && storeReviews === null) {
    return (
      <section className="mt-10 rounded-3xl border border-vextro-border bg-white p-6 shadow-sm sm:p-9">
        <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
          Customer Reviews
        </span>
        <p className="mt-4 text-sm text-vextro-muted">
          Loading reviews...
        </p>
      </section>
    );
  }

  if (errorMessage) {
    return (
      <section className="mt-10 rounded-3xl border border-vextro-border bg-white p-6 shadow-sm sm:p-9">
        <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
          Customer Reviews
        </span>
        <p className="mt-4 text-sm text-red-600">{errorMessage}</p>
      </section>
    );
  }

  return (
    <section className="mt-10 rounded-3xl border border-vextro-border bg-white p-6 shadow-sm sm:p-9">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
            {comparesMarketplaces
              ? "Customer Reviews by Marketplace"
              : "Customer Reviews"}
          </span>
          <h2 className="mt-3 text-3xl font-black tracking-tight text-vextro-ink sm:text-4xl">
            {comparesMarketplaces
              ? "Compare what buyers said"
              : communitySources.length > 0
                ? "What buyers and visitors said"
                : `What ${platformGroups[0]?.label ?? "buyers"} buyers said`}
          </h2>
          <p className="mt-3 text-sm leading-7 text-vextro-muted">
            {comparesMarketplaces
              ? "Each marketplace's own rating and review count, with the reviews VEXTRO could read and how its review-risk engine scored them. Use this to decide which marketplace to buy from — not just which one is cheaper."
              : "The marketplace's own rating and review count, with the reviews VEXTRO could read and how its review-risk engine scored each one."}
          </p>
        </div>
        <span className="rounded-full border border-vextro-border bg-white px-4 py-2 text-xs font-black text-vextro-muted">
          {marketplaceTotal.toLocaleString()}{" "}
          {marketplaceTotal === 1 ? "buyer rating" : "buyer ratings"} ·{" "}
          {shownTotal} shown
        </span>
      </div>

      {comparesMarketplaces ? (
        <TrustRecommendation groups={platformGroups} />
      ) : null}

      <div
        className={`mt-6 grid items-start gap-5 ${
          boxCount > 2
            ? "lg:grid-cols-2 xl:grid-cols-3"
            : boxCount > 1
              ? "lg:grid-cols-2"
              : ""
        }`}
      >
        {platformGroups.map((group) =>
          group.code === "daraz" && darazSummary ? (
            <DarazRatingBox
              key={group.code}
              summary={darazSummary}
              group={group}
            />
          ) : group.total > 0 ? (
            <PlatformReviewBox
              key={group.code}
              label={group.label}
              group={group}
            />
          ) : (
            <EmptyPlatformCard
              key={group.code}
              label={group.label}
              marketplace={group.marketplace}
              isListed={group.isListed}
            />
          ),
        )}
        {boxCount === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-3xl border border-dashed border-slate-300 bg-white p-8 text-center">
            <span className="text-4xl" aria-hidden="true">
              💬
            </span>
            <h4 className="mt-3 text-base font-black text-vextro-ink">
              No customer reviews for this product yet
            </h4>
            <p className="mt-2 text-xs leading-6 text-vextro-muted">
              None of the stores selling it has published a review VEXTRO
              can read. Reviews appear here as soon as one does.
            </p>
          </div>
        ) : null}
        {communitySources.map((source) => (
          <CommunitySourceBox key={source.source} source={source} />
        ))}
      </div>

      <p className="mt-6 text-[11px] leading-5 text-vextro-muted">
        Reviews are refreshed automatically each time VEXTRO's crawlers
        read the stores — no action needed on your part.
      </p>
    </section>
  );
}

export default ReviewsPanel;
