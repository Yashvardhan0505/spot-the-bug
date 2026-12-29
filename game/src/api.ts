import type { BugType, LeaderboardRow, Mode, Round, Stats, Verdict } from "../shared/api.ts";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function call<T>(path: string, data?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, data === undefined ? {} : { method: "POST", body: JSON.stringify(data) });
  } catch {
    throw new ApiError(0, "No connection to the server. Check your internet and try again.");
  }
  const result = await response.json<any>().catch(() => ({ error: "The server sent something unexpected. Try again." }));
  if (!response.ok || result.error) throw new ApiError(response.status, result.error ?? "Something went wrong. Try again.");
  return result;
}

/** A random id for this browser: keeps the daily round to one try and the stats to first tries. */
function player(): string {
  try {
    const saved = localStorage.getItem("player");
    if (saved) return saved;
    const id = crypto.randomUUID();
    localStorage.setItem("player", id);
    return id;
  } catch {
    return crypto.randomUUID(); // storage is blocked: play anyway
  }
}

export const startRound = (mode: Mode) => call<Round>("rounds", { mode, player: player() });
export const nextQuestion = (id: string) => call<Round>(`rounds/${id}/next`, {});
export const sendAnswer = (id: string, index: number, line: number, bugType: BugType) =>
  call<Verdict>(`rounds/${id}/answer`, { index, line, bugType });
export const sendName = (id: string, name: string) => call<{ name: string }>(`rounds/${id}/name`, { name });
export const getLeaderboard = (mode: Mode) => call<LeaderboardRow[]>(`leaderboard?mode=${mode}`);
export const getStats = () => call<Stats>("stats");
