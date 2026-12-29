import type { Snippet } from "./snippets.ts";

export const ROUND_LENGTH = 10;
const LEVEL = { easy: 0, medium: 1, hard: 2 };

/** ROUND_LENGTH different snippets, easiest first. random() returns 0 <= x < 1. */
export function pick(snippets: Snippet[], random: () => number): Snippet[] {
  const pool = [...snippets];
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  return pool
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
