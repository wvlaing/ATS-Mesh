import { useEffect, useState } from "react";
import { getJSON, postJSON, type Status } from "./api";

const IDLE: Status = {
  running: false,
  done: 0,
  total: 0,
  error: null,
  last_run: null,
  last_new: null,
  last_failed: 0
};

/** The "pull new jobs" state. `finished` counts pulls that ended while this page
 *  was open, so the table knows when to re-read the jobs. */
export function usePull() {
  const [status, setStatus] = useState<Status | null>(null);
  const [lost, setLost] = useState(false);
  const [finished, setFinished] = useState(0);
  const running = status?.running ?? false;

  // pick up a pull that is already running (e.g. started in another tab)
  useEffect(() => {
    getJSON<Status>("/api/status")
      .then(setStatus)
      .catch(() => setLost(true));
  }, []);

  // while one runs, ask how far along it is
  useEffect(() => {
    if (!running) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const s = await getJSON<Status>("/api/status");
        if (stop) return;
        setLost(false);
        setStatus(s);
        if (s.running) timer = setTimeout(poll, 1500);
        else setFinished((n) => n + 1);
      } catch {
        if (stop) return;
        setLost(true);
        setStatus((s) => s && { ...s, running: false });
      }
    };
    timer = setTimeout(poll, 1500);
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [running]);

  async function refresh() {
    setStatus((s) => ({
      ...(s ?? IDLE),
      running: true,
      done: 0,
      total: 0,
      error: null
    }));
    try {
      setStatus(await postJSON<Status>("/api/refresh"));
    } catch (err) {
      console.error(err);
    }
  }

  return { status, running, lost, finished, refresh };
}
