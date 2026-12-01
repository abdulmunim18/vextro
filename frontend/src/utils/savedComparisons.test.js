import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  formatCapacityLabel,
  describeGuidance,
  getAlertState,
  getDiscount,
  getPriceDomain,
} from "./consumerDisplay";
import {
  isComparisonSaved,
  readSavedComparisons,
  removeSavedComparison,
  saveComparison,
} from "./savedComparisons";

const phones = [
  { id: 2, name: "Phone B" },
  { id: 1, name: "Phone A" },
];

describe("saved comparisons", () => {
  beforeEach(() => {
    const values = new Map();
    vi.stubGlobal("localStorage", {
      getItem: (key) => values.get(key) ?? null,
      setItem: (key, value) => values.set(key, value),
    });
  });

  it("saves the same products once, whatever their order", () => {
    saveComparison(7, phones);
    saveComparison(7, [...phones].reverse());

    expect(readSavedComparisons(7).length).toBe(1);
    expect(isComparisonSaved(7, phones)).toBe(true);
  });

  it("keeps each account's comparisons apart", () => {
    saveComparison(7, phones);

    expect(readSavedComparisons(8)).toEqual([]);
  });

  it("removes one comparison", () => {
    saveComparison(7, phones);
    removeSavedComparison(7, readSavedComparisons(7)[0].key);

    expect(readSavedComparisons(7)).toEqual([]);
  });

  it("ignores stored values it cannot read", () => {
    localStorage.setItem("vextro.savedComparisons.7", "not json");
    expect(readSavedComparisons(7)).toEqual([]);

    localStorage.setItem("vextro.savedComparisons.7", '[{"key":"1"}]');
    expect(readSavedComparisons(7)).toEqual([]);
  });
});

describe("consumer display", () => {
  it("shows a discount only when there is one", () => {
    expect(getDiscount(90, 100)).toBe(10);
    expect(getDiscount(100, 100)).toBe(null);
    expect(getDiscount(100, null)).toBe(null);
  });

  it("does not stretch a tiny price change over the whole chart", () => {
    expect(getPriceDomain([40000, 39999])).toEqual([38999, 41000]);
    expect(getPriceDomain([100])).toEqual([97, 103]);
    expect(getPriceDomain([100, 80])).toEqual(["auto", "auto"]);
    expect(getPriceDomain([])).toEqual(["auto", "auto"]);
  });

  it("leaves out memory the store does not state", () => {
    expect(formatCapacityLabel(8, 128)).toBe("8GB, 128GB");
    expect(formatCapacityLabel(null, 1024)).toBe("1TB");
    expect(formatCapacityLabel(null, null)).toBe("");
  });

  it("does not call a price that never moved a good time to buy", () => {
    const guidance = {
      current_lowest_price: "100.00",
      is_personalized: false,
      // Averaged over every model, so it must not be used.
      recent_average_price: "140.00",
      reasons: ["Near the observed low."],
      suggestion: "buy_now",
    };
    const unchanged = {
      average_price: "100.00",
      highest: { price: "100.00" },
      lowest: { price: "100.00" },
      points: [{ lowest: null }, { lowest: "100.00" }],
    };

    expect(describeGuidance(guidance, unchanged).title).toBe(
      "Price is steady",
    );
    expect(describeGuidance(guidance, unchanged).belowAverage).toBe(0);
    expect(
      describeGuidance({ ...guidance, is_personalized: true }, unchanged)
        .title,
    ).toBe("Good time to buy!");

    const dropped = {
      ...unchanged,
      average_price: "125.00",
      highest: { price: "150.00" },
    };
    expect(describeGuidance(guidance, dropped).title).toBe(
      "Good time to buy!",
    );
    expect(describeGuidance(guidance, dropped).belowAverage).toBe(20);
    expect(describeGuidance(null, null).title).toBe("Not enough data yet");
  });

  it("shows a paused alert as paused even after it was reached", () => {
    expect(getAlertState({ is_active: true, is_triggered: false })).toBe(
      "active",
    );
    expect(getAlertState({ is_active: true, is_triggered: true })).toBe(
      "reached",
    );
    expect(getAlertState({ is_active: false, is_triggered: true })).toBe(
      "paused",
    );
  });
});
