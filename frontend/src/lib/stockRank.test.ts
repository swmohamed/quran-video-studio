import { describe, expect, it } from "vitest";
import type { StockItem } from "../types";
import { rankStockItems } from "./stockRank";

const video = (id: string, queryScore: number, duration: number): StockItem => ({
  provider: "pexels",
  id,
  kind: "video",
  thumb: null,
  preview: null,
  url: `${id}.mp4`,
  width: 1080,
  height: 1920,
  duration,
  orientation: "portrait",
  author: "",
  name: id,
  queryScore,
  suitScore: 0,
});

describe("rankStockItems", () => {
  it("keeps an exact subject result above an unrelated longer video", () => {
    const ranked = rankStockItems([
      video("ocean-short", 0, 9),
      video("mountain-long", 2, 90),
    ], 42, "portrait");

    expect(ranked.map((item) => item.id)).toEqual(["ocean-short", "mountain-long"]);
  });
});
