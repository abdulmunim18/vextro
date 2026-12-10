import { useEffect, useState } from "react";

import { getCategories } from "../services/catalogService";
import { productCountsBySlug } from "../utils/categories";

// One request per page load: the header and the home page both ask.
let countsRequest = null;

function loadCategoryCounts() {
  countsRequest ??= getCategories()
    .then((data) => productCountsBySlug(data.items))
    .catch((error) => {
      // Let the next page that asks try again.
      countsRequest = null;
      throw error;
    });

  return countsRequest;
}

// Product counts by category slug, or null until they arrive (and if the
// request fails), so callers can leave empty categories out of the page.
export function useCategoryCounts() {
  const [counts, setCounts] = useState(null);

  useEffect(() => {
    let isCurrent = true;

    loadCategoryCounts()
      .then((value) => {
        if (isCurrent) {
          setCounts(value);
        }
      })
      .catch(() => {});

    return () => {
      isCurrent = false;
    };
  }, []);

  return counts;
}
