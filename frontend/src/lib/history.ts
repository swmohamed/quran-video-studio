export interface HistoryState<T> {
  past: T[];
  present: T;
  future: T[];
}

export type HistoryAction<T> =
  | { type: "commit"; value: T }
  | { type: "undo" }
  | { type: "redo" }
  | { type: "reset"; value: T };

export interface HistoryOptions<T> {
  limit?: number;
  equals?: (left: T, right: T) => boolean;
}

export function createHistory<T>(initialValue: T): HistoryState<T> {
  return { past: [], present: initialValue, future: [] };
}

export function canUndo<T>(history: HistoryState<T>): boolean {
  return history.past.length > 0;
}

export function canRedo<T>(history: HistoryState<T>): boolean {
  return history.future.length > 0;
}

export function createHistoryReducer<T>({
  limit = 50,
  equals = Object.is,
}: HistoryOptions<T> = {}): (state: HistoryState<T>, action: HistoryAction<T>) => HistoryState<T> {
  const boundedLimit = Math.max(0, Math.floor(limit));

  return (state, action) => {
    switch (action.type) {
      case "commit": {
        if (equals(state.present, action.value)) return state;
        const past = boundedLimit === 0
          ? []
          : [...state.past, state.present].slice(-boundedLimit);
        return { past, present: action.value, future: [] };
      }
      case "undo": {
        const previous = state.past.at(-1);
        if (previous === undefined) return state;
        return {
          past: state.past.slice(0, -1),
          present: previous,
          future: [state.present, ...state.future].slice(0, boundedLimit),
        };
      }
      case "redo": {
        const next = state.future[0];
        if (next === undefined) return state;
        return {
          past: boundedLimit === 0 ? [] : [...state.past, state.present].slice(-boundedLimit),
          present: next,
          future: state.future.slice(1),
        };
      }
      case "reset":
        return createHistory(action.value);
    }
  };
}
