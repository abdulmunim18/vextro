import { useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../context/useAuth";
import { useToast } from "../context/useToast";
import { comparisonPath } from "../utils/comparisonSelection";
import {
  isComparisonSaved,
  readSavedComparisons,
  removeSavedComparison,
  saveComparison,
} from "../utils/savedComparisons";
import { formatTimeAgo } from "../utils/smeDashboard";
import { SMECard } from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";

// A consumer's saved comparisons. `current` is the products being compared
// now, as [{ id, name }], and adds a button that saves them.
export default function SavedComparisons({ current = [] }) {
  const { user, isAuthenticated, hasRole } = useAuth();
  const showToast = useToast();
  // The list lives in browser storage; this renders it again after a change.
  const [, setRevision] = useState(0);

  if (!isAuthenticated || !hasRole("consumer")) return null;

  const saved = readSavedComparisons(user.id);
  const canSave = current.length >= 2;
  const isSaved = canSave && isComparisonSaved(user.id, current);

  function update(isDone, message) {
    setRevision((revision) => revision + 1);
    showToast(
      isDone ? message : "Your browser did not allow this change.",
      { isError: !isDone },
    );
  }

  return (
    <div className="mt-6 grid text-left">
      <SMECard
        action={
          canSave ? (
            <button
              className="sme-primary-button flex min-h-9 items-center gap-2 px-4 text-xs"
              disabled={isSaved}
              onClick={() =>
                update(
                  saveComparison(user.id, current),
                  "Comparison saved.",
                )
              }
              type="button"
            >
              <SMEIcon
                className="size-4"
                name={isSaved ? "check" : "plus"}
              />
              {isSaved ? "Saved" : "Save this comparison"}
            </button>
          ) : null
        }
        info="Saved comparisons are kept in this browser only. They open with current prices."
        title="Saved Comparisons"
      >
        {saved.length > 0 ? (
          <ul className="grid gap-3 lg:grid-cols-2">
            {saved.map((entry) => (
              <li
                className="sme-lift flex items-center gap-3 rounded-lg border border-(--sme-line) p-3"
                key={entry.key}
              >
                <span
                  className="grid size-10 shrink-0 place-items-center rounded-full"
                  data-tone="blue"
                >
                  <SMEIcon name="scale" />
                </span>
                <Link
                  className="min-w-0 flex-1 text-xs hover:text-(--sme-accent-text)"
                  to={comparisonPath(entry.products)}
                >
                  <span className="line-clamp-2 font-semibold">
                    {entry.products.map(({ name }) => name).join(" vs ")}
                  </span>
                  <span className="text-(--sme-muted)">
                    Saved {formatTimeAgo(entry.savedAt)}
                  </span>
                </Link>
                <button
                  aria-label={`Remove the comparison of ${entry.products
                    .map(({ name }) => name)
                    .join(" and ")}`}
                  className="grid size-8 shrink-0 place-items-center rounded-md text-(--sme-muted) hover:bg-(--sme-red-soft) hover:text-(--sme-red)"
                  onClick={() =>
                    update(
                      removeSavedComparison(user.id, entry.key),
                      "Comparison removed.",
                    )
                  }
                  type="button"
                >
                  <SMEIcon className="size-4" name="trash" />
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="py-6 text-center text-sm text-(--sme-muted)">
            {canSave
              ? "Save this comparison to open it again later."
              : "You have no saved comparisons. Compare two or three products, then save them here."}
          </p>
        )}
      </SMECard>
    </div>
  );
}
