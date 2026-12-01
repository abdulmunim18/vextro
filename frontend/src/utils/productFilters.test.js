import { describe, expect, it } from "vitest";

import {
  NO_FILTERS,
  buildProductQuery,
  getFilterError,
  readSearch,
  writeSearch,
} from "./productFilters";

const read = (query) => readSearch(new URLSearchParams(query));

describe("product search address", () => {
  it("starts with no filters", () => {
    expect(read("")).toEqual({
      filters: NO_FILTERS,
      sort: "relevance",
      page: 1,
      pageSize: 24,
    });
    expect(writeSearch(read("")).toString()).toBe("");
  });

  it("keeps the whole search", () => {
    const address =
      "q=galaxy&category=tablets&min=5000&max=90000&rating=4&stock=available&sort=price_asc&page=3&show=48&platform=daraz&platform=priceoye";

    expect(writeSearch(read(address)).toString()).toBe(address);
  });

  it("still opens old category links", () => {
    expect(read("category=smartphones").filters.category).toBe(
      "mobile-phones",
    );
  });

  it("ignores values the API would reject", () => {
    expect(
      read(
        "min=-5&max=abc&rating=9&stock=maybe&sort=toString&page=0&show=7&platform=BAD!",
      ),
    ).toEqual(read(""));
  });
});

describe("product request", () => {
  it("uses the top bar marketplaces only when the search has none", () => {
    expect(buildProductQuery(read(""), ["daraz"]).platform_codes).toEqual([
      "daraz",
    ]);
    expect(
      buildProductQuery(read("platform=shophive"), ["daraz"]).platform_codes,
    ).toEqual(["shophive"]);
  });

  it("asks for in-stock products only when chosen", () => {
    expect(buildProductQuery(read("")).is_available).toBe("");
    expect(buildProductQuery(read("stock=available")).is_available).toBe(
      "true",
    );
    expect(buildProductQuery(read("stock=unavailable")).is_available).toBe(
      "false",
    );
  });

  it("explains a price range that cannot match", () => {
    expect(getFilterError({ minPrice: "", maxPrice: "" })).toBe("");
    expect(getFilterError({ minPrice: "10", maxPrice: "20" })).toBe("");
    expect(getFilterError({ minPrice: "20", maxPrice: "10" })).not.toBe("");
    expect(getFilterError({ minPrice: "-1", maxPrice: "" })).not.toBe("");
  });
});
