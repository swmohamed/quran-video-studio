import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { MediaPreview } from "./MediaPreview";

let visibility: (entries: { isIntersecting: boolean }[]) => void;
beforeEach(() => {
  vi.stubGlobal("IntersectionObserver", class {
    constructor(callback: typeof visibility) { visibility = callback; }
    observe() {}
    disconnect() {}
  });
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("uses a decoded still when the poster fails, without autoplay", () => {
  const { container } = render(<MediaPreview thumb="broken.jpg" src="ocean.mp4" kind="video" label="Ocean" />);
  act(() => visibility([{ isIntersecting: true }]));
  fireEvent.error(screen.getByRole("img"));
  const video = container.querySelector("video")!;
  expect(video).not.toBeNull();
  Object.defineProperty(video, "duration", { configurable: true, value: 12 });
  fireEvent.loadedMetadata(video);
  expect(video.currentTime).toBe(1);
  fireEvent.seeked(video);
  expect(video).not.toHaveClass("opacity-0");
  expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
});

it("loads video on explicit preview and pauses when it leaves view", () => {
  const { container } = render(<MediaPreview thumb="ocean.jpg" src="ocean.mp4" kind="video" label="Ocean" />);
  act(() => visibility([{ isIntersecting: true }]));
  expect(container.querySelector("video")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Preview Ocean" }));
  expect(HTMLMediaElement.prototype.play).toHaveBeenCalledOnce();
  act(() => visibility([{ isIntersecting: false }]));
  expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled();
});

it("does not report an intentional playback interruption as a media failure", async () => {
  vi.mocked(HTMLMediaElement.prototype.play).mockRejectedValue(new DOMException("Playback interrupted", "AbortError"));
  render(<MediaPreview thumb="ocean.jpg" src="ocean.mp4" kind="video" label="Ocean" />);
  act(() => visibility([{ isIntersecting: true }]));
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Preview Ocean" })));
  expect(screen.getByRole("button", { name: "Preview Ocean" })).toHaveTextContent("Preview video");
  expect(screen.queryByText("Retry preview")).not.toBeInTheDocument();
});
