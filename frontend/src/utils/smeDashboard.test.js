import { describe, expect, it } from "vitest";

import {
  buildRange,
  countDays,
  formatRange,
  formatTimeAgo,
  getPageNumbers,
  getRangeError,
  getToday,
  shiftDate,
} from "./smeDashboard";

describe("SME dashboard dates", () => {
  it("includes both ends of a range", () => {
    expect(countDays({ start: "2026-11-24", end: "2026-11-30" })).toBe(7);
    expect(countDays(buildRange(30))).toBe(30);
    expect(buildRange(7).end).toBe(getToday());
  });

  it("moves across month and year boundaries", () => {
    expect(shiftDate("2026-12-31", 1)).toBe("2027-01-01");
    expect(shiftDate("2026-03-01", -1)).toBe("2026-02-28");
  });

  it("formats a range like the date picker", () => {
    expect(formatRange({ start: "2026-05-12", end: "2026-05-19" })).toBe(
      "May 12 – May 19, 2026",
    );
  });

  it("rejects ranges the backend refuses", () => {
    const today = getToday();

    expect(getRangeError({ start: "", end: today })).not.toBe("");
    expect(
      getRangeError({ start: today, end: shiftDate(today, -1) }),
    ).not.toBe("");
    expect(
      getRangeError({ start: today, end: shiftDate(today, 1) }),
    ).not.toBe("");
    expect(
      getRangeError({ start: shiftDate(today, -90), end: today }),
    ).not.toBe("");
    expect(
      getRangeError({ start: shiftDate(today, -89), end: today }),
    ).toBe("");
  });

  it("does not invent a time for an alert without one", () => {
    expect(formatTimeAgo(null)).toBe("Now");
  });
});

describe("pagination", () => {
  it("marks skipped pages", () => {
    expect(getPageNumbers(1, 3)).toEqual([1, 2, 3]);
    expect(getPageNumbers(1, 10)).toEqual([1, 2, null, 10]);
    expect(getPageNumbers(5, 10)).toEqual([1, null, 4, 5, 6, null, 10]);
    expect(getPageNumbers(1, 0)).toEqual([]);
  });
});
