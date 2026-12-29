import type { BugType, Difficulty, Language } from "../shared/api.ts";
import data from "./snippets.json" with { type: "json" };

export interface Snippet {
  id: string;
  public: { language: Language; task: string; difficulty: Difficulty; code: string[] };
  secret: {
    faulty_line: number;
    fixed_line: string;
    bug_type: BugType;
    explanation: string;
    proof_test: string[];
    source: { problem: string; license: string; model: string; date: string };
  };
}

export const SNIPPETS = data as unknown as Snippet[];
export const BY_ID = new Map(SNIPPETS.map((s) => [s.id, s]));
