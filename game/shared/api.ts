// What the browser and the server say to each other.
export const BUG_TYPES = {
  "off-by-one": "A count, index or range is one too high or too low",
  "edge-case": "Right for normal input, wrong for empty, zero or boundary input",
  logic: "The condition or calculation itself is wrong",
  "wrong-api": "A library function doesn't do what the code expects",
  security: "Input can make the code do something unsafe",
  performance: "Right result, but far too slow",
} as const;
export type BugType = keyof typeof BUG_TYPES;
export type Mode = "daily" | "random";
export type Difficulty = "easy" | "medium" | "hard";
export type Language = "python" | "javascript";

export const BONUS_SECONDS = 60; // the speed bonus is gone after this; there is no time limit
export const MAX_POINTS = 200; // per question
export const NAME_LENGTH = 20;

/** All the browser learns about a snippet before answering. */
export interface Question {
  index: number;
  language: Language;
  difficulty: Difficulty;
  task: string;
  code: string[];
  /** Milliseconds since the server first showed it. */
  elapsed: number;
}

export interface Mark {
  lineOk: boolean;
  typeOk: boolean;
  points: number;
}

export interface Round {
  id: string;
  mode: Mode;
  /** UTC date, e.g. 2026-12-29. */
  day: string;
  total: number;
  score: number;
  marks: Mark[];
  name: string | null;
  /** Null once the round is finished. */
  question: Question | null;
}

export interface Verdict extends Mark {
  score: number;
  faultyLine: number;
  fixedLine: string;
  bugType: BugType;
  explanation: string;
  proofTest: string[];
  /** The model that wrote the code, or null for an example made for the game. */
  model: string | null;
}

export interface LeaderboardRow {
  name: string;
  score: number;
  seconds: number;
}

export interface Rate {
  label: string;
  answers: number;
  /** Share of first answers that clicked the right line, 0 to 1. */
  found: number;
}

export interface Stats {
  players: number;
  answers: number;
  byType: Rate[];
  hardest: Rate[];
}
