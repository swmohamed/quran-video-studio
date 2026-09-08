import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import type { BackgroundSetResult } from "../../types";
import { BackgroundStyleSet } from "./BackgroundStyleSet";

vi.mock("./AiVisualSettings", () => ({ AiVisualSettings: () => null }));
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("ignores recommendations from an earlier style request", async () => {
  const replies: ((result: BackgroundSetResult) => void)[] = [];
  vi.spyOn(api, "backgroundSet").mockImplementation(() => new Promise((resolve) => replies.push(resolve)));
  render(<BackgroundStyleSet platform="tiktok" audioDuration={17} onAdd={vi.fn()} onAddAll={vi.fn()} onManualSearch={vi.fn()} />);
  expect(screen.getByText(/خلفيات عمودية هادئة/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Find 3 videos" }));
  fireEvent.click(screen.getByRole("radio", { name: "Symbolic" }));
  fireEvent.click(screen.getByRole("button", { name: "Find 3 videos" }));
  expect(replies).toHaveLength(2);
  await act(async () => replies[1]({ clips: [], note: "Current symbolic results" } as unknown as BackgroundSetResult));
  await act(async () => replies[0]({ clips: [], note: "Stale nature results" } as unknown as BackgroundSetResult));
  expect(screen.getByText("Current symbolic results")).toBeInTheDocument();
  expect(screen.queryByText("Stale nature results")).not.toBeInTheDocument();
});
