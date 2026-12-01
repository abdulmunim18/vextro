const key = "vextro.comparison";

export function readComparisonSelection() {
  try {
    const items = JSON.parse(sessionStorage.getItem(key) ?? "[]");
    if (!Array.isArray(items)) return [];
    const valid = items.filter((item) => Number.isSafeInteger(item?.id) && item.id > 0 && typeof item.name === "string");
    return [...new Map(valid.map(({ id, name }) => [id, { id, name }])).values()].slice(0, 3);
  } catch {
    return [];
  }
}

export function saveComparisonSelection(items) {
  try {
    if (items.length) sessionStorage.setItem(key, JSON.stringify(items.map(({ id, name }) => ({ id, name }))));
    else sessionStorage.removeItem(key);
  } catch {
    // The catalog still supports an in-memory selection when storage is disabled.
  }
}

export function comparisonPath(items) {
  return items.length >= 2 ? `/compare?ids=${items.map(({ id }) => id).join(",")}` : "";
}
