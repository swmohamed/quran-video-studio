import { describe, expect, it } from "vitest";
import { canRedo, canUndo, createHistory, createHistoryReducer } from "./history";

describe("history reducer", () => {
  it("supports undo and redo", () => {
    const reduce = createHistoryReducer<number>();
    let state = createHistory(1);
    state = reduce(state, { type: "commit", value: 2 });
    state = reduce(state, { type: "commit", value: 3 });
    expect(canUndo(state)).toBe(true);
    state = reduce(state, { type: "undo" });
    expect(state.present).toBe(2);
    expect(canRedo(state)).toBe(true);
    state = reduce(state, { type: "redo" });
    expect(state.present).toBe(3);
  });

  it("bounds history and clears redo after a new commit", () => {
    const reduce = createHistoryReducer<number>({ limit: 2 });
    let state = createHistory(0);
    for (const value of [1, 2, 3]) state = reduce(state, { type: "commit", value });
    expect(state.past).toEqual([1, 2]);
    state = reduce(state, { type: "undo" });
    state = reduce(state, { type: "commit", value: 9 });
    expect(state.future).toEqual([]);
    expect(state.present).toBe(9);
  });

  it("ignores equivalent commits and resets atomically", () => {
    const reduce = createHistoryReducer<{ n: number }>({ equals: (a, b) => a.n === b.n });
    const initial = { n: 1 };
    let state = createHistory(initial);
    expect(reduce(state, { type: "commit", value: { n: 1 } })).toBe(state);
    state = reduce(state, { type: "commit", value: { n: 2 } });
    state = reduce(state, { type: "reset", value: { n: 7 } });
    expect(state).toEqual({ past: [], present: { n: 7 }, future: [] });
  });
});
