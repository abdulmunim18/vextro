import { useToast } from "../context/useToast";
import { useWatchlist } from "../context/useWatchlist";
import SMEIcon from "./SMEIcon";

export default function WatchlistButton({
  productId,
  showLabel = false,
  className = "",
}) {
  const { isWatchlisted, pendingIds, toggle } = useWatchlist();
  const showToast = useToast();
  const saved = isWatchlisted(productId);
  const pending = pendingIds.has(Number(productId));
  const label = saved ? "Remove from watchlist" : "Save to watchlist";

  async function handleClick(event) {
    event.preventDefault();
    event.stopPropagation();
    try {
      const isSaved = await toggle(productId);
      showToast(
        isSaved ? "Added to your watchlist." : "Removed from your watchlist.",
      );
    } catch (error) {
      showToast(error.message, { isError: true });
    }
  }

  return (
      <button
        className={
          "inline-flex min-h-10 items-center justify-center gap-2 rounded-md border px-4 text-sm font-semibold transition active:scale-95 disabled:cursor-wait disabled:opacity-60 " +
          (saved
            ? "border-(--sme-accent-text) bg-(--sme-accent-soft) text-(--sme-accent-text)"
            : "border-(--sme-line) bg-(--sme-card) text-(--sme-muted) hover:border-(--sme-accent-text) hover:text-(--sme-accent-text)") +
          " " + className
        }
        type="button"
        aria-label={label}
        aria-pressed={saved}
        title={label}
        disabled={pending}
        onClick={handleClick}
      >
        <SMEIcon
          className={`size-4.5 ${pending ? "animate-pulse" : ""}`}
          isFilled={saved}
          name="heart"
        />
        {showLabel ? (
          <span>{saved ? "In Watchlist" : "Add to Watchlist"}</span>
        ) : null}
      </button>
  );
}
