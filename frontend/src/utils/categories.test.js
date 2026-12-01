import { describe, expect, it } from "vitest";

import { headerCategoryLinks, nestCategories, shopCategoryGroups, statesMemory } from "./categories";

const categories = [
  { id: 1, parent_id: null, slug: "electronics", name: "Electronics" },
  { id: 2, parent_id: 1, slug: "mobile-phones", name: "Mobile Phones" },
  { id: 3, parent_id: 1, slug: "laptops", name: "Laptops" },
  { id: 4, parent_id: null, slug: "home-appliances", name: "Home Appliances" },
  { id: 5, parent_id: 4, slug: "air-conditioners", name: "Air Conditioners" },
  { id: 6, parent_id: 4, slug: "televisions", name: "Televisions" },
  { id: 7, parent_id: null, slug: "smartphones", name: "Smartphones" },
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
      .map((slug, i) => ({ id: 20 + i, parent_id: null, slug }));
    expect(listed(nestCategories([...categories, ...extra])))
      .toEqual(listed(nestCategories(categories)));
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
