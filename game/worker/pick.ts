import type { Snippet } from "./snippets.ts";

export const ROUND_LENGTH = 10;
export const MAX_PER_TYPE = 3; // most snippets are logic bugs; without a limit "logic" is always a good guess
const LEVEL = { easy: 0, medium: 1, hard: 2 };

/** ROUND_LENGTH different snippets, at most MAX_PER_TYPE of one bug type, easiest first. random() returns 0 <= x < 1. */
export function pick(snippets: Snippet[], random: () => number): Snippet[] {
  const pool = [...snippets];
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  const taken = new Map<string, number>();
  const mixed: Snippet[] = [];
  const spare: Snippet[] = []; // over the limit: used only if the round would be too short
  for (const s of pool) {
    const n = taken.get(s.secret.bug_type) ?? 0;
    taken.set(s.secret.bug_type, n + 1);
    (n < MAX_PER_TYPE ? mixed : spare).push(s);
  }
  return [...mixed, ...spare]
    .slice(0, ROUND_LENGTH)
    .sort((a, b) => LEVEL[a.public.difficulty] - LEVEL[b.public.difficulty]);
}

/** The same numbers for the same text, so everyone gets the same daily round (FNV-1a, then mulberry32). */
export function seeded(text: string): () => number {
  let state = 2166136261;
  for (const c of text) state = Math.imul(state ^ c.charCodeAt(0), 16777619);
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
