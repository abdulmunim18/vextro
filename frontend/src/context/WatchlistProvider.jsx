import { useCallback, useEffect, useMemo, useState } from "react";

import WatchlistContext from "./watchlist-context";
import {
  addToWatchlist,
  getWatchlist,
  removeFromWatchlist,
} from "../services/watchlistService";
import { getApiErrorMessage } from "../utils/apiError";

export default function WatchlistProvider({ children }) {
  const [items, setItems] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [pendingIds, setPendingIds] = useState(() => new Set());
  const [errorMessage, setErrorMessage] = useState("");

  const load = useCallback(async () => {
    setIsLoading(true);
    setErrorMessage("");
    try {
      const response = await getWatchlist();
      setItems(Array.isArray(response?.items) ? response.items : []);
    } catch (error) {
      setErrorMessage(getApiErrorMessage(error, "Unable to load your watchlist."));
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    let isMounted = true;
    getWatchlist()
      .then((response) => {
        if (isMounted) {
          setItems(Array.isArray(response?.items) ? response.items : []);
        }
      })
      .catch((error) => {
        if (isMounted) {
          setErrorMessage(getApiErrorMessage(
            error,
            "Unable to load your watchlist.",
          ));
        }
      })
      .finally(() => {
        if (isMounted) setIsLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, []);

  const productIds = useMemo(
    () => new Set(items.map((item) => Number(item.canonical_product_id))),
    [items],
  );

  const toggle = useCallback(async (productId) => {
    const numericId = Number(productId);
    if (!Number.isInteger(numericId) || numericId < 1) return false;

    setPendingIds((current) => new Set(current).add(numericId));
    setErrorMessage("");
    try {
      if (productIds.has(numericId)) {
        await removeFromWatchlist(numericId);
        setItems((current) => current.filter(
          (item) => Number(item.canonical_product_id) !== numericId,
        ));
        return false;
      }

      const created = await addToWatchlist(numericId);
      setItems((current) => {
        if (current.some(
          (item) => Number(item.canonical_product_id) === numericId,
        )) return current;
        return [created, ...current];
      });
      return true;
    } catch (error) {
      const message = getApiErrorMessage(
        error,
        "Unable to update your watchlist.",
      );
      setErrorMessage(message);
      throw new Error(message, { cause: error });
    } finally {
      setPendingIds((current) => {
        const next = new Set(current);
        next.delete(numericId);
        return next;
      });
    }
  }, [productIds]);

  const value = useMemo(() => ({
    items,
    isLoading,
    errorMessage,
    pendingIds,
    isWatchlisted: (productId) => productIds.has(Number(productId)),
    toggle,
    reload: load,
  }), [items, isLoading, errorMessage, pendingIds, productIds, toggle, load]);

  return (
    <WatchlistContext.Provider value={value}>
      {children}
    </WatchlistContext.Provider>
  );
}
