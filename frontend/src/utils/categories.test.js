import { describe, expect, it } from "vitest";

import {
  groupsWithProducts,
  headerCategoryLinks,
  linksWithProducts,
  nestCategories,
  productCountsBySlug,
  shopCategoryGroups,
  statesMemory,
} from "./categories";

const categories = [
  { id: 1, parent_id: null, slug: "electronics", name: "Electronics", product_count: 9 },
  { id: 2, parent_id: 1, slug: "mobile-phones", name: "Mobile Phones", product_count: 5 },
  { id: 3, parent_id: 1, slug: "laptops", name: "Laptops", product_count: 4 },
  { id: 4, parent_id: null, slug: "home-appliances", name: "Home Appliances", product_count: 3 },
  { id: 5, parent_id: 4, slug: "air-conditioners", name: "Air Conditioners", product_count: 1 },
  { id: 6, parent_id: 4, slug: "televisions", name: "Televisions", product_count: 2 },
  { id: 7, parent_id: null, slug: "smartphones", name: "Smartphones", product_count: 0 },
];

const listed = (entries) =>
  entries.map(({ category, nested }) => `${nested ? "  " : ""}${category.slug}`);

describe("nestCategories", () => {
  it("puts each appliance under Home Appliances", () => {
    expect(listed(nestCategories(categories))).toEqual([
      "mobile-phones",
      "laptops",
      "home-appliances",
      "  air-conditioners",
      "  televisions",
    ]);
  });

  it("never offers the Electronics parent or the old smartphones slug", () => {
    const slugs = nestCategories(categories).map(({ category }) => category.slug);

    expect(slugs).not.toContain("electronics");
    expect(slugs).not.toContain("smartphones");
  });

  it("hides unrelated categories even when the API still returns them", () => {
    const extra = ["fashion", "cosmetics", "shoes", "watches", "power-banks"]
      .map((slug, i) => ({ id: 20 + i, parent_id: null, slug, product_count: 3 }));
    expect(listed(nestCategories([...categories, ...extra])))
      .toEqual(listed(nestCategories(categories)));
  });

  it("leaves out a category with no products", () => {
    const withEmpty = [
      ...categories,
      { id: 8, parent_id: 4, slug: "microwave-ovens", name: "Microwave Ovens", product_count: 0 },
    ];

    expect(listed(nestCategories(withEmpty))).toEqual(listed(nestCategories(categories)));
  });

  it("still shows categories from an API that sends no counts", () => {
    const withoutCounts = categories.map((category) => {
      const copy = { ...category };
      delete copy.product_count;
      return copy;
    });

    expect(listed(nestCategories(withoutCounts))).toEqual(listed(nestCategories(categories)));
  });
});

describe("categories with products", () => {
  const counts = productCountsBySlug([
    ...categories,
    { id: 8, parent_id: 4, slug: "microwave-ovens", product_count: 0 },
    { id: 9, parent_id: 1, slug: "tablets" },
  ]);

  it("reads each category's product count, null when the API sends none", () => {
    expect(counts["mobile-phones"]).toBe(5);
    expect(counts["microwave-ovens"]).toBe(0);
    expect(counts.tablets).toBeNull();
  });

  it("keeps header links whose category has products or an unknown count", () => {
    // Wearables and Audio are not in the API's list at all.
    expect(linksWithProducts(headerCategoryLinks, counts).map((link) => link.slug))
      .toEqual(["mobile-phones", "tablets", "laptops", "home-appliances"]);
  });

  it("shows no links before the counts arrive or when they fail", () => {
    expect(linksWithProducts(headerCategoryLinks, null)).toEqual([]);
    expect(groupsWithProducts(shopCategoryGroups, null)).toEqual([]);
  });

  it("trims the home page groups and drops a group left empty", () => {
    const groups = groupsWithProducts(shopCategoryGroups, counts);

    expect(groups.map((group) => [group.title, group.items.map((item) => item.slug)])).toEqual([
      ["Devices", ["mobile-phones", "tablets", "laptops"]],
      ["Appliances", ["home-appliances", "air-conditioners", "televisions"]],
    ]);
    expect(groupsWithProducts(shopCategoryGroups, { laptops: 2, televisions: 0 }).map((group) => group.title))
      .toEqual(["Devices"]);
  });
});

describe("statesMemory", () => {
  it("leaves RAM and storage to the categories that have them", () => {
    expect(statesMemory("mobile-phones")).toBe(true);
    expect(statesMemory("laptops")).toBe(true);
    expect(statesMemory("air-conditioners")).toBe(false);
    expect(statesMemory("audio-and-earbuds")).toBe(false);
    expect(statesMemory("fashion")).toBe(false);
    expect(statesMemory("cosmetics")).toBe(false);
    expect(statesMemory("shoes")).toBe(false);
    expect(statesMemory("watches")).toBe(false);
  });
});

describe("shopCategoryGroups", () => {
  it("offers only devices and appliances", () => {
    const slugs = shopCategoryGroups.flatMap((group) =>
      group.items.map((item) => item.slug),
    );

    expect(slugs).toHaveLength(11);
    expect(new Set(slugs).size).toBe(11);
    expect(slugs).toEqual(expect.arrayContaining([
      "mobile-phones",
      "tablets",
      "laptops",
      "smart-watches",
      "audio-and-earbuds",
      "home-appliances",
    ]));
    expect(slugs).not.toContain("electronics");
    expect(slugs).not.toContain("fashion");
    expect(slugs).not.toContain("cosmetics");
    expect(slugs).not.toContain("shoes");
  });

  it("matches the six screenshot navigation categories in order", () => {
    expect(headerCategoryLinks.map((link) => link.label)).toEqual([
      "Smartphones", "Tablets", "Laptops", "Wearables", "Audio", "Appliances",
    ]);
  });

  it("points the header at categories in that list", () => {
    const slugs = new Set(
      shopCategoryGroups.flatMap((group) => group.items.map((item) => item.slug)),
    );

    expect(headerCategoryLinks.map((link) => link.slug).every((slug) => slugs.has(slug))).toBe(true);
  });
});
