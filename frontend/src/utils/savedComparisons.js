// Comparisons a shopper keeps. They are stored in this browser only, under
// the account's own key.
const MAXIMUM_SAVED = 30;

function storageKey(userId) {
  return `vextro.savedComparisons.${userId}`;
}

function comparisonKey(products) {
  return products
    .map(({ id }) => id)
    .sort((first, second) => first - second)
    .join(",");
}

function isValid(entry) {
  return (
    typeof entry?.key === "string" &&
    !Number.isNaN(Date.parse(entry.savedAt)) &&
    Array.isArray(entry.products) &&
    entry.products.length >= 2 &&
    entry.products.every(
      (product) =>
        Number.isSafeInteger(product?.id) && typeof product.name === "string",
    )
  );
}

export function readSavedComparisons(userId) {
  try {
    const entries = JSON.parse(
      localStorage.getItem(storageKey(userId)) ?? "[]",
    );
    return Array.isArray(entries) ? entries.filter(isValid) : [];
  } catch {
    return [];
  }
}

function write(userId, entries) {
  try {
    localStorage.setItem(storageKey(userId), JSON.stringify(entries));
    return true;
  } catch {
    return false;
  }
}

export function isComparisonSaved(userId, products) {
  const key = comparisonKey(products);
  return readSavedComparisons(userId).some((entry) => entry.key === key);
}

// Returns false when the browser refuses to store the comparison.
export function saveComparison(userId, products, now = new Date()) {
  const key = comparisonKey(products);
  const others = readSavedComparisons(userId).filter(
    (entry) => entry.key !== key,
  );

  return write(
    userId,
    [
      {
        key,
        savedAt: now.toISOString(),
        products: products.map(({ id, name }) => ({ id, name })),
      },
      ...others,
    ].slice(0, MAXIMUM_SAVED),
  );
}

export function removeSavedComparison(userId, key) {
  return write(
    userId,
    readSavedComparisons(userId).filter((entry) => entry.key !== key),
  );
}
