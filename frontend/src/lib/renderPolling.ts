import type { JobSnapshot } from "../types";

/** One request at a time; transient failures preserve the live job and retry. */
export function pollRenderJob(
  id: string,
  fetchJob: (id: string) => Promise<JobSnapshot>,
  onSnapshot: (job: JobSnapshot) => void,
  onConnectionError: (message: string) => void,
  onMissing: () => void,
) {
  let stopped = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let failures = 0;
  const tick = async () => {
    try {
      const job = await fetchJob(id);
      if (stopped) return;
      failures = 0;
      onSnapshot(job);
      if (job.state !== "queued" && job.state !== "running") return;
    } catch (error) {
      if (stopped) return;
      if (error && typeof error === "object" && "status" in error && error.status === 404) {
        onMissing();
        return;
      }
      failures++;
      onConnectionError(error instanceof Error ? error.message : String(error));
    }
    timer = setTimeout(tick, Math.min(8000, 500 * 2 ** Math.min(failures, 4)));
  };
  void tick();
  return () => { stopped = true; clearTimeout(timer); };
}

const ACTIVE_RENDER_KEY = "qvs.active-render";
export function rememberRender(id: string | null) {
  try {
    if (id) localStorage.setItem(ACTIVE_RENDER_KEY, id);
    else localStorage.removeItem(ACTIVE_RENDER_KEY);
  } catch { /* Editing and rendering still work without persistent storage. */ }
}
export function recalledRender(): string | null {
  try { return localStorage.getItem(ACTIVE_RENDER_KEY); } catch { return null; }
}
