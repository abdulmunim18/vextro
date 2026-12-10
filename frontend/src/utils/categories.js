// Categories the filter never offers: the Electronics parent and the old
// "smartphones" slug, whose products live under mobile-phones.
export const HIDDEN_CATEGORY_SLUGS = new Set(["electronics", "smartphones"]);

// Phones, tablets, laptops and the small electronics that state RAM or
// storage. Every other category, including fashion, cosmetics and shoes,
// leaves those fields off the product page.
const WITH_MEMORY = new Set([
  "mobile-phones",
  "laptops",
  "tablets",
  "power-banks",
  "mobile-accessories",
]);

export function statesMemory(categorySlug) {
  return WITH_MEMORY.has(categorySlug);
}

// Shopper categories shown in the main navigation and category directory.
export const shopCategoryGroups = [
  {
    title: "Devices",
    items: [
      { icon: "📱", label: "Smartphones", slug: "mobile-phones" },
      { icon: "📲", label: "Tablets", slug: "tablets" },
      { icon: "💻", label: "Laptops", slug: "laptops" },
      { icon: "⌚", label: "Wearables", slug: "smart-watches" },
      { icon: "🎧", label: "Audio", slug: "audio-and-earbuds" },
    ],
  },
  {
    title: "Appliances",
    items: [
      { icon: "🏠", label: "Appliances", slug: "home-appliances" },
      { icon: "❄️", label: "Air Conditioners", slug: "air-conditioners" },
      { icon: "📺", label: "Televisions", slug: "televisions" },
      { icon: "🧊", label: "Refrigerators", slug: "refrigerators" },
      { icon: "🧺", label: "Washing Machines", slug: "washing-machines" },
      { icon: "🍲", label: "Microwave Ovens", slug: "microwave-ovens" },
    ],
  },
];

export const headerCategoryLinks = [
  { label: "Smartphones", slug: "mobile-phones" },
  { label: "Tablets", slug: "tablets" },
  { label: "Laptops", slug: "laptops" },
  { label: "Wearables", slug: "smart-watches" },
  { label: "Audio", slug: "audio-and-earbuds" },
  { label: "Appliances", slug: "home-appliances" },
];

// Product counts from GET /categories, keyed by category slug. A count the
// API does not send (an API older than the count) is null: unknown.
export function productCountsBySlug(categories = []) {
  return Object.fromEntries(
    categories.map((category) => [category.slug, category.product_count ?? null]),
  );
}

// The links whose category holds products: it must be in the API's list
// and not have a count of 0. Without counts (still loading, or the request
// failed) none are shown: a link to an empty category is worse than none.
export function linksWithProducts(links, counts) {
  if (!counts) {
    return [];
  }

  return links.filter((link) => link.slug in counts && counts[link.slug] !== 0);
}

// shopCategoryGroups trimmed the same way; a group left empty is dropped.
export function groupsWithProducts(groups, counts) {
  return groups
    .map((group) => ({ ...group, items: linksWithProducts(group.items, counts) }))
    .filter((group) => group.items.length > 0);
}

export const SHOP_CATEGORY_SLUGS = new Set(
  shopCategoryGroups.flatMap((group) => group.items.map((item) => item.slug)),
);

// Shown categories in filter order: each one whose parent is shown sits
// under it (Air Conditioners under Home Appliances); the rest stand alone.
// A category with no products is left out.
export function nestCategories(categories) {
  const shown = categories.filter(
    (category) =>
      SHOP_CATEGORY_SLUGS.has(category.slug) && category.product_count !== 0,
  );
  const shownIds = new Set(shown.map((category) => category.id));

  return shown
    .filter((category) => !shownIds.has(category.parent_id))
    .flatMap((top) => [
      { category: top, nested: false },
      ...shown
        .filter((category) => category.parent_id === top.id)
        .map((category) => ({ category, nested: true })),
    ]);
}
