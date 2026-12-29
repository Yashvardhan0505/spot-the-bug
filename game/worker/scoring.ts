import { BONUS_SECONDS, type Mark } from "../shared/api.ts";

/** 100 for the line, plus up to 50 for speed and 50 for the bug type. Without the right line, nothing counts. */
export function score(lineOk: boolean, typeOk: boolean, ms: number): Mark {
  const left = Math.max(0, 1 - Math.max(0, ms) / (BONUS_SECONDS * 1000));
  const points = lineOk ? 100 + Math.round(50 * left) + (typeOk ? 50 : 0) : 0;
  return { lineOk, typeOk, points };
}
