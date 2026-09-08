import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { HighQualityVideo } from "./HighQualityVideo";

class ResizeObserverMock {
  observe() {}
  disconnect() {}
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(document, "fullscreenElement");
  Reflect.deleteProperty(document, "exitFullscreen");
  Reflect.deleteProperty(HTMLElement.prototype, "requestFullscreen");
});

function prepareVideo(container: HTMLElement) {
  const stage = screen.getByLabelText("Test player");
  Object.defineProperties(stage, {
    offsetWidth: { configurable: true, value: 380 },
    offsetHeight: { configurable: true, value: 540 },
    clientWidth: { configurable: true, value: 378 },
    clientHeight: { configurable: true, value: 538 },
  });
  vi.spyOn(stage, "getBoundingClientRect").mockReturnValue({ x: 0, y: 0, top: 0, left: 0, right: 190, bottom: 270, width: 190, height: 270, toJSON: () => ({}) });
  const video = container.querySelector("video")!;
  Object.defineProperties(video, {
    readyState: { configurable: true, value: HTMLMediaElement.HAVE_CURRENT_DATA },
    videoWidth: { configurable: true, value: 1080 },
    videoHeight: { configurable: true, value: 1920 },
    duration: { configurable: true, value: 40 },
    paused: { configurable: true, value: true },
  });
  return { stage, video, output: container.querySelectorAll("canvas")[0] };
}

it("draws a paused seek at the visible canvas size after a transformed preview layout", () => {
  vi.stubGlobal("ResizeObserver", ResizeObserverMock);
  vi.stubGlobal("devicePixelRatio", 2);
  const drawImage = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage, fillRect: vi.fn() } as unknown as CanvasRenderingContext2D);
  const { container } = render(<HighQualityVideo src="first.mp4" label="Test player" />);
  const { video, output } = prepareVideo(container);

  fireEvent.loadedData(video);
  // 378×538 content box, transformed by .5 and rendered at DPR 2: no stage
  // border is included and no final browser resize is needed.
  expect(output.width).toBe(378);
  expect(output.height).toBe(538);
  drawImage.mockClear();
  Object.defineProperty(video, "currentTime", { configurable: true, value: 8 });
  fireEvent.seeked(video);
  expect(drawImage).toHaveBeenCalled();
});

it("hides a previous frame immediately when its source changes", () => {
  vi.stubGlobal("ResizeObserver", ResizeObserverMock);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage: vi.fn(), fillRect: vi.fn() } as unknown as CanvasRenderingContext2D);
  const view = render(<HighQualityVideo src="first.mp4" label="Test player" />);
  const { video, output } = prepareVideo(view.container);
  fireEvent.loadedData(video);
  expect(output).not.toHaveClass("hidden");

  view.rerender(<HighQualityVideo src="second.mp4" label="Test player" />);
  expect(output).toHaveClass("hidden");
});

it("redraws the first presented frame even while paused", () => {
  vi.stubGlobal("ResizeObserver", ResizeObserverMock);
  const drawImage = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage, fillRect: vi.fn() } as unknown as CanvasRenderingContext2D);
  const { container } = render(<HighQualityVideo src="first.mp4" label="Test player" />);
  const { video } = prepareVideo(container);
  let presented: (() => void) | undefined;
  Object.defineProperty(video, "requestVideoFrameCallback", { configurable: true, value: vi.fn((callback: () => void) => { presented = callback; return 1; }) });
  Object.defineProperty(video, "cancelVideoFrameCallback", { configurable: true, value: vi.fn() });
  fireEvent.loadedData(video);
  expect(presented).toBeDefined();
  drawImage.mockClear();
  act(() => presented?.());
  expect(drawImage).toHaveBeenCalledTimes(2);
  expect(video.paused).toBe(true);
});

it("toggles document fullscreen and exposes the matching accessible label", async () => {
  vi.stubGlobal("ResizeObserver", ResizeObserverMock);
  const requestFullscreen = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(HTMLElement.prototype, "requestFullscreen", { configurable: true, value: requestFullscreen });
  let fullscreenElement: Element | null = null;
  Object.defineProperty(document, "fullscreenElement", { configurable: true, get: () => fullscreenElement });
  Object.defineProperty(document, "exitFullscreen", { configurable: true, value: vi.fn().mockResolvedValue(undefined) });
  const { container } = render(<HighQualityVideo src="test.mp4" label="Test player" showControls />);
  const { stage } = prepareVideo(container);

  fireEvent.click(screen.getByRole("button", { name: "Fullscreen video" }));
  expect(requestFullscreen).toHaveBeenCalledWith();
  fullscreenElement = stage;
  await act(async () => { document.dispatchEvent(new Event("fullscreenchange")); });
  fireEvent.click(screen.getByRole("button", { name: "Exit fullscreen" }));
  expect(document.exitFullscreen).toHaveBeenCalledWith();
});
