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

// The 40 categories a shopper can open. Electronics itself stays hidden;
// its children are listed here on their own.
export const shopCategoryGroups = [
  {
    title: "Phones & electronics",
    items: [
      { icon: "📱", label: "Smartphones", slug: "mobile-phones" },
      { icon: "💻", label: "Laptops", slug: "laptops" },
      { icon: "📲", label: "Tablets", slug: "tablets" },
      { icon: "⌚", label: "Smart Watches", slug: "smart-watches" },
      { icon: "🎧", label: "Audio", slug: "audio-and-earbuds" },
      { icon: "🔋", label: "Power Banks", slug: "power-banks" },
      { icon: "🔌", label: "Mobile Accessories", slug: "mobile-accessories" },
      { icon: "📷", label: "Cameras", slug: "cameras" },
      { icon: "🎮", label: "Gaming", slug: "gaming" },
      { icon: "🖥️", label: "Monitors", slug: "monitors" },
      { icon: "🖨️", label: "Printers", slug: "printers" },
    ],
  },
  {
    title: "Home appliances",
    items: [
      { icon: "🏠", label: "Home Appliances", slug: "home-appliances" },
      { icon: "❄️", label: "Air Conditioners", slug: "air-conditioners" },
      { icon: "📺", label: "Televisions", slug: "televisions" },
      { icon: "🧊", label: "Refrigerators", slug: "refrigerators" },
      { icon: "🧺", label: "Washing Machines", slug: "washing-machines" },
      { icon: "🍲", label: "Microwave Ovens", slug: "microwave-ovens" },
    ],
  },
  {
    title: "Fashion",
    items: [
      { icon: "👗", label: "Fashion", slug: "fashion" },
      { icon: "👔", label: "Men's Clothing", slug: "mens-clothing" },
      { icon: "👚", label: "Women's Clothing", slug: "womens-clothing" },
      { icon: "🧒", label: "Kids' Clothing", slug: "kids-clothing" },
      { icon: "⌚", label: "Watches", slug: "watches" },
      { icon: "👜", label: "Bags & Luggage", slug: "bags-and-luggage" },
      { icon: "💍", label: "Jewellery", slug: "jewellery" },
      { icon: "🕶️", label: "Sunglasses", slug: "sunglasses" },
    ],
  },
  {
    title: "Cosmetics",
    items: [
      { icon: "💄", label: "Cosmetics", slug: "cosmetics" },
      { icon: "💋", label: "Makeup", slug: "makeup" },
      { icon: "🧴", label: "Skincare", slug: "skincare" },
      { icon: "💇", label: "Hair Care", slug: "hair-care" },
      { icon: "🌸", label: "Fragrances", slug: "fragrances" },
      { icon: "🧼", label: "Personal Care", slug: "personal-care" },
    ],
  },
  {
    title: "Shoes",
    items: [
      { icon: "👟", label: "Shoes", slug: "shoes" },
      { icon: "👟", label: "Sneakers", slug: "sneakers" },
      { icon: "🩴", label: "Sandals", slug: "sandals" },
      { icon: "👞", label: "Formal Shoes", slug: "formal-shoes" },
      { icon: "👶", label: "Kids' Shoes", slug: "kids-shoes" },
    ],
  },
  {
    title: "Home & living",
    items: [
      { icon: "🛋️", label: "Home & Living", slug: "home-and-living" },
      { icon: "🪑", label: "Furniture", slug: "furniture" },
      { icon: "🍴", label: "Kitchen & Dining", slug: "kitchen" },
      { icon: "🛏️", label: "Bedding", slug: "bedding" },
    ],
  },
];

export const headerCategoryLinks = [
  { label: "Smartphones", slug: "mobile-phones" },
  { label: "Watches", slug: "watches" },
  { label: "Fashion", slug: "fashion" },
  { label: "Cosmetics", slug: "cosmetics" },
  { label: "Shoes", slug: "shoes" },
  { label: "Laptops", slug: "laptops" },
  { label: "Audio", slug: "audio-and-earbuds" },
  { label: "Appliances", slug: "home-appliances" },
];

// Shown categories in filter order: each one whose parent is shown sits
// under it (Air Conditioners under Home Appliances); the rest stand alone.
export function nestCategories(categories) {
  const shown = categories.filter(
    (category) => !HIDDEN_CATEGORY_SLUGS.has(category.slug),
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
