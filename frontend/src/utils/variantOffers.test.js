import { describe, expect, it } from "vitest";
import { buildSpecifications } from "./productSpecifications";
import { buildVariantOffers, optionsForDimension, selectOffers } from "./variantOffers";

describe("variant offer selection", () => {
  const variants = [
    { id: 1, color: "Blue", storage_gb: 128 },
    { id: 2, color: "blue", storage_gb: 128 },
    { id: 3, color: "Blue", storage_gb: 256 },
    { id: 4, color: "Black", storage_gb: 256 },
    { id: 5, storage_gb: 128 },
  ];
  const offers = [1, 2, 3, 4, 5].map((id) => ({
    id, product_variant_id: id, is_available: id !== 3, current_price: 100 - id,
  }));
  const model = buildVariantOffers(variants, offers);
  const blue = { color: "blue", storage_gb: "128gb" };
  const ids = (listings) => listings.map((listing) => listing.id);

  it("groups equivalent variant IDs and marks offers with unstated colors", () => {
    const chosen = selectOffers(model, blue);
    expect(ids(chosen.exactListings)).toEqual([2, 1]);
    // Listing 5 states no color, but has the same storage.
    expect(ids(chosen.offers)).toEqual([5, 2, 1]);
    expect([...chosen.unconfirmed]).toEqual([[5, ["color"]]]);
    // It is cheaper, but it is not confirmed.
    expect(chosen.best.id).toBe(2);
    expect(chosen.fields).toEqual({ color: "Blue", storage_gb: "128GB" });
  });

  it("covers every listing when no color is chosen", () => {
    const all = selectOffers(model, {});
    // Listing 5 states no color. Listing 3 is sold out, so it comes last.
    expect(ids(all.listings)).toEqual([5, 4, 2, 1, 3]);
    expect(ids(all.offers)).toEqual([5, 4, 2, 1]);
    expect(all.fields).toEqual({});
    expect(ids(selectOffers(model, { storage_gb: "128gb" }).listings)).toEqual([5, 2, 1]);
    expect(all.best.id).toBe(5);
    expect(ids(selectOffers(model, { color: "", storage_gb: "128gb" }).listings)).toEqual([5]);
    expect(model.optionText.get(5)).toBe("Color not stated · 128GB storage");
    expect(model.optionText.get(4)).toBe("Black · 256GB storage");
  });

  it("offers All first and keeps the other choices", () => {
    const [all, ...colors] = optionsForDimension(model, 0, blue);
    expect(all.label).toBe("All colors");
    expect(all.choices).toEqual({ storage_gb: "128gb" });
    expect(all.count).toBe(3);
    expect(all.isActive).toBe(false);
    expect(colors.map((option) => option.label)).toEqual(["Black", "Blue", "Not specified"]);
    expect(optionsForDimension(model, 0, {})[0].isActive).toBe(true);
    expect(optionsForDimension(model, 0, {})[0].count).toBe(5);
    expect(optionsForDimension(model, 1, blue)[0].choices).toEqual({ color: "blue" });

    const single = buildVariantOffers([], [{ id: 8, product_variant: { id: 1, color: "Red" }, is_available: true }]);
    expect(optionsForDimension(single, 0, {}).map((option) => [option.label, option.isActive])).toEqual([["Red", true]]);
  });

  it("compares listings without a color by RAM and storage", () => {
    const phone = (id, color, storage_gb, ram_gb, is_available = true) => ({
      id,
      is_available,
      current_price: 100 + id,
      product_variant: { id, color, storage_gb, ram_gb },
    });
    const phones = buildVariantOffers([], [
      phone(1, "Grey", 256, 8, false),
      phone(2, "Grey", 512, 12),
      phone(3, "Navy", 128, 8),
      phone(4, null, 256, 8),
      phone(5, null, 128, 8),
      phone(6, null, 256, null),
      phone(7, null, null, null),
      phone(8, null, 256, 12),
    ]);

    // 5 and 8 are no Grey model. 7 states nothing to compare.
    const grey = selectOffers(phones, { color: "grey" });
    expect(ids(grey.listings)).toEqual([2, 4, 6, 1]);
    expect([...grey.unconfirmed]).toEqual([[4, ["color"]], [6, ["color"]]]);

    const small = selectOffers(phones, { color: "grey", storage_gb: "256gb", ram_gb: "8gb" });
    expect(ids(small.listings)).toEqual([4, 6, 1]);
    expect([...small.unconfirmed]).toEqual([[4, ["color"]], [6, ["color", "RAM"]]]);
    expect(small.best.id).toBe(4);

    // The Grey 256GB phone is sold out, but a possible match is not.
    expect(optionsForDimension(phones, 1, { color: "grey" }).find((option) => option.label === "256GB").soldOut).toBe(false);
    expect(ids(selectOffers(phones, { color: "" }).listings)).toEqual([4, 5, 6, 7, 8]);
    expect(selectOffers(phones, {}).unconfirmed.size).toBe(0);
  });

  it("treats Gray and Grey as one color", () => {
    const grays = buildVariantOffers([], ["Awesome Gray", "Awesome Grey", "Navy"].map((color, index) => ({
      id: index + 1, is_available: true, current_price: index, product_variant: { id: index + 1, color },
    })));
    expect(optionsForDimension(grays, 0, {}).map((option) => option.label)).toEqual(["All colors", "Awesome Gray", "Navy"]);
    expect(ids(selectOffers(grays, { color: "awesome grey" }).listings)).toEqual([1, 2]);
    expect(selectOffers(grays, { color: "awesome grey" }).unconfirmed.size).toBe(0);
  });

  it("keeps other models out of the possible matches", () => {
    const laptop = (id, color, processor, ram_gb) => ({
      id,
      is_available: true,
      current_price: id,
      product_variant: { id, color, ram_gb, variant_attributes: { identity: { processor } } },
    });
    const laptops = buildVariantOffers([], [
      laptop(1, "Silver", "i7-13620h", 16),
      laptop(2, null, "i7-13620h", 16),
      laptop(3, null, "i5-13420h", 16),
      laptop(4, null, null, 16),
    ]);
    expect(ids(selectOffers(laptops, { color: "silver" }).listings)).toEqual([1, 2, 4]);
    // A chosen processor must be stated.
    expect(ids(selectOffers(laptops, { color: "silver", processor: "i7-13620h" }).listings)).toEqual([1, 2]);

    // Earbuds have only a color, so there is nothing else to compare.
    const earbuds = buildVariantOffers([], [
      { id: 1, is_available: true, product_variant: { id: 1, color: "Black" } },
      { id: 2, is_available: true, product_variant: { id: 2, color: "White" } },
      { id: 3, is_available: true, product_variant: { id: 3 } },
    ]);
    expect(ids(selectOffers(earbuds, { color: "black" }).listings)).toEqual([1, 3]);
  });

  it("makes the specifications follow the options", () => {
    const product = {
      specifications: {
        ram: "8GB",
        storage_capacity: "256GB",
        storage_options: "256GB",
        chipset: ": Exynos",
        battery_capacity: ": OctaCore",
      },
    };
    const phone = (id, color, storage_gb, ram_gb) => ({
      id, is_available: true, current_price: id, product_variant: { id, color, storage_gb, ram_gb },
    });
    const phones = buildVariantOffers([], [
      phone(1, "Navy", 256, 8),
      phone(2, "Grey", 512, 12),
      phone(3, null, 1024, null),
    ]);
    const rowsFor = (choices) => {
      const { rows, optionKeys } = buildSpecifications(product, phones, selectOffers(phones, choices));
      expect(optionKeys).toEqual(["color", "storage_capacity", "ram"]);
      return Object.fromEntries(rows);
    };

    expect(rowsFor({ storage_gb: "512gb" })).toEqual({
      color: "Grey", ram: "12GB", storage_capacity: "512GB", chipset: "Exynos",
    });
    expect(rowsFor({}).storage_capacity).toBe("256GB, 512GB, 1TB");
    expect(rowsFor({}).ram).toBe("8GB, 12GB");
    expect(rowsFor({ storage_gb: "1tb" }).ram).toBe("Not stated by the store");
  });

  it("drops a display size that repeats one screen option", () => {
    const tvs = buildVariantOffers([], [43, 50].map((size) => ({
      id: size, is_available: true, product_variant: { id: size, variant_attributes: { identity: { screen_in: size } } },
    })));
    const rowsFor = (display) => Object.fromEntries(
      buildSpecifications({ specifications: { display } }, tvs, selectOffers(tvs, { screen_in: "50″" })).rows,
    );
    expect(rowsFor("43 inches")).toEqual({ screen: "50″" });
    expect(rowsFor("QLED 60Hz")).toEqual({ screen: "50″", display: "QLED 60Hz" });
  });

  it("finds nothing for an option that no longer exists", () => {
    expect(selectOffers(model, { color: "pink" }).isFound).toBe(false);
    expect(selectOffers(buildVariantOffers([], []), {}).listings).toEqual([]);
  });

  it("keeps sold-out configurations selectable and distinguishes incompatible options", () => {
    const find = (index, choices, label) =>
      optionsForDimension(model, index, choices).find((option) => option.label === label);
    const large = find(1, blue, "256GB");
    expect(large.choices).toEqual({ color: "blue", storage_gb: "256gb" });
    expect(large.soldOut).toBe(true);
    expect(large.listed).toBe(true);
    // Black has no 128GB, so storage goes back to All.
    const black = find(0, blue, "Black").choices;
    expect(black).toEqual({ color: "black" });
    expect(find(1, black, "128GB").choices).toBe(null);
    expect(find(1, black, "128GB").soldOut).toBe(false);
  });

  it("keeps offers accessible without variant metadata and honors new category specs", () => {
    expect(ids(selectOffers(buildVariantOffers([], [{ id: 7, is_available: true }]), {}).offers)).toEqual([7]);
    const watch = { id: 9, variant_attributes: { identity: { case_size_mm: 42, band_size: "Small" } } };
    const watchModel = buildVariantOffers([], [{ product_variant: watch, is_available: true }]);
    expect(watchModel.configs[0].fields).toEqual({ case_size_mm: "42 mm", band_size: "Small" });
    expect(buildVariantOffers(variants, []).configs.every((config) => !config.offers.length)).toBe(true);
  });
});
