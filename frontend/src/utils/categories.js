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

export const SHOP_CATEGORY_SLUGS = new Set(
  shopCategoryGroups.flatMap((group) => group.items.map((item) => item.slug)),
);

// Shown categories in filter order: each one whose parent is shown sits
// under it (Air Conditioners under Home Appliances); the rest stand alone.
export function nestCategories(categories) {
  const shown = categories.filter(
    (category) => SHOP_CATEGORY_SLUGS.has(category.slug),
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
