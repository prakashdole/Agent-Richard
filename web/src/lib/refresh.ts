// Start a source refresh and follow its job until it reports an outcome.
import { useCallback, useState } from "react";
import { errorText, get, post } from "./api";
import { invalidate } from "./query";
import type { Job } from "./types";
import { toast } from "../ui/ui";

export function useRefresh() {
  const [running, setRunning] = useState(false);
  const run = useCallback(async (path = "/refresh") => {
    setRunning(true);
    try {
      const { job_id } = await post<{ job_id: string }>(path);
      for (let i = 0; i < 90; i++) {
        const job = await get<Job>(`/jobs/${job_id}`);
        if (job.state === "succeeded") {
          toast("Refresh finished.");
          return;
        }
        if (job.state === "failed" || job.state === "cancelled" || job.state === "retryable") {
          toast(`Refresh ${job.state === "cancelled" ? "cancelled" : "failed"}. ${job.error?.message ?? "Check source states in Settings."}`, { error: true });
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
      toast("The refresh is still running. Source states update when it ends.");
    } catch (error) {
      toast(`Refresh failed. ${errorText(error)}`, { error: true });
    } finally {
      setRunning(false);
      invalidate("/home", "/intel", "/sources", "/alerts", "/connect", "/briefing");
    }
  }, []);
  return { running, run };
}
