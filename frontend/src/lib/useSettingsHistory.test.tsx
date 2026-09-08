import { StrictMode } from "react";
import { act, renderHook } from "@testing-library/react";
import { expect, it } from "vitest";
import { DEFAULT_SETTINGS } from "./settings";
import { useSettingsHistory } from "./useSettingsHistory";

it("undoes and redoes exactly one edit under React Strict Mode", () => {
  const { result } = renderHook(() => useSettingsHistory(() => structuredClone(DEFAULT_SETTINGS)), { wrapper: StrictMode });
  act(() => result.current.update((s) => ({ ...s, quality: "max" })));
  act(() => result.current.update((s) => ({ ...s, resolution: "uhd" })));
  expect(result.current.history.past).toHaveLength(2);
  act(() => result.current.undo());
  expect(result.current.settings.quality).toBe("max");
  expect(result.current.settings.resolution).toBe("fhd");
  act(() => result.current.redo());
  expect(result.current.settings.resolution).toBe("uhd");
  expect(result.current.history.past).toHaveLength(2);
});
