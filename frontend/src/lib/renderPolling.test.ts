import { afterEach, expect, it, vi } from "vitest";
import type { JobSnapshot } from "../types";
import { pollRenderJob } from "./renderPolling";

const running: JobSnapshot = { id: "test", state: "running", stage: "Encoding", progress: 0.5, detail: "", error: null, result: null };
afterEach(() => vi.useRealTimers());

it("recovers from a temporary network error without reporting a failed render", async () => {
  vi.useFakeTimers();
  const done = { ...running, state: "succeeded" as const, progress: 1 };
  const fetchJob = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(running).mockResolvedValueOnce(done);
  const update = vi.fn(), offline = vi.fn(), missing = vi.fn();
  const stop = pollRenderJob("test", fetchJob, update, offline, missing);
  await vi.advanceTimersByTimeAsync(1600);
  expect(offline).toHaveBeenCalledOnce();
  expect(update.mock.calls.map(([job]) => job.state)).toEqual(["running", "succeeded"]);
  expect(missing).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(10000);
  expect(fetchJob).toHaveBeenCalledTimes(3);
  stop();
});

it("ignores an in-flight response after unmount and stops on missing jobs", async () => {
  vi.useFakeTimers();
  let resolve!: (job: JobSnapshot) => void;
  const pending = new Promise<JobSnapshot>((done) => { resolve = done; });
  const update = vi.fn(), missing = vi.fn();
  const stop = pollRenderJob("test", () => pending, update, vi.fn(), missing);
  stop();
  resolve(running);
  await vi.advanceTimersByTimeAsync(1000);
  expect(update).not.toHaveBeenCalled();
  const fetchJob = vi.fn().mockRejectedValue({ status: 404 });
  pollRenderJob("test", fetchJob, update, vi.fn(), missing);
  await vi.advanceTimersByTimeAsync(10000);
  expect(missing).toHaveBeenCalledOnce();
  expect(fetchJob).toHaveBeenCalledOnce();
});
