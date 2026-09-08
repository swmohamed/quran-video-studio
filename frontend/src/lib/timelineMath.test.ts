import { describe, expect, it } from "vitest";
import { fitPxPerSecond, formatTimelineTime, parseTimelineTime, reorderInsertion, rulerStep, snapTimelineTime } from "./timelineMath";

describe("timelineMath", () => {
  it("chooses readable ruler intervals", () => {
    expect(rulerStep(100)).toBe(1);
    expect(rulerStep(20)).toBe(5);
  });

  it("fits and snaps in pixel space", () => {
    expect(fitPxPerSecond(600, 10)).toBe(60);
    expect(fitPxPerSecond(800, 300)).toBeCloseTo(800 / 300);
    expect(snapTimelineTime(4.92, [0, 5, 10], 100)).toBe(5);
    expect(snapTimelineTime(4.8, [5], 100)).toBe(4.8);
  });

  it("parses and formats precise times", () => {
    expect(parseTimelineTime("1:02.25")).toBe(62.25);
    expect(parseTimelineTime("1:60")).toBeNull();
    expect(parseTimelineTime("nope")).toBeNull();
    expect(formatTimelineTime(62.25, 2)).toBe("1:02.25");
    expect(formatTimelineTime(62, 0)).toBe("1:02");
    expect(formatTimelineTime(59.999, 2)).toBe("1:00.00");
  });

  it("reorders by insertion position", () => {
    expect(reorderInsertion(["a", "b", "c"], 0, 3)).toEqual(["b", "c", "a"]);
    expect(reorderInsertion(["a", "b", "c"], 2, 0)).toEqual(["c", "a", "b"]);
  });
});
