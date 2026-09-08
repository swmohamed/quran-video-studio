import { useCallback, useReducer } from "react";
import type { SetStateAction } from "react";
import type { EditorSettings } from "../types";
import { createHistory, createHistoryReducer } from "./history";
import type { HistoryState } from "./history";

const reduceHistory = createHistoryReducer<EditorSettings>({
  limit: 40,
  equals: (a, b) => a === b || JSON.stringify(a) === JSON.stringify(b),
});
type Action = { type: "update"; update: SetStateAction<EditorSettings> } | { type: "undo" | "redo" };

// Pure reducer: React may replay a reducer in Strict Mode. History must not
// mutate refs or issue nested state updates while React computes a new state.
export function settingsHistoryReducer(state: HistoryState<EditorSettings>, action: Action) {
  if (action.type === "update") {
    const value = typeof action.update === "function" ? action.update(state.present) : action.update;
    return reduceHistory(state, { type: "commit", value });
  }
  return reduceHistory(state, action);
}

export function useSettingsHistory(load: () => EditorSettings) {
  const [history, dispatch] = useReducer(settingsHistoryReducer, undefined, () => createHistory(load()));
  const update = useCallback((value: SetStateAction<EditorSettings>) => dispatch({ type: "update", update: value }), []);
  const undo = useCallback(() => dispatch({ type: "undo" }), []);
  const redo = useCallback(() => dispatch({ type: "redo" }), []);
  return { history, settings: history.present, update, undo, redo };
}
