import { MAX_POINTS, type Round } from "../shared/api.ts";

/** The text a player shares: one square per question, no spoilers. */
export function shareText(round: Round, address: string): string {
  const squares = round.marks.map((m) => (m.lineOk ? (m.typeOk ? "🟩" : "🟨") : "🟥")).join("");
  const title = round.mode === "daily" ? `Spot the Bug, daily ${round.day}` : "Spot the Bug";
  return `${title}\n${round.score}/${round.total * MAX_POINTS} ${squares}\n${address}`;
}
