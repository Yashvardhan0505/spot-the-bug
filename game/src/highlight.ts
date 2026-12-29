import type { Language } from "../shared/api.ts";

export type Token = [kind: "" | "comment" | "string" | "number" | "keyword", text: string];

const WORDS = {
  python: "and as assert break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return True try while with yield",
  javascript: "await break case catch class const continue default do else false finally for function if in instanceof let new null of return switch throw true try typeof undefined var while",
};
const pattern = (comment: string, string: string, words: string) =>
  new RegExp(`(${comment})|(${string})|(\\b\\d[\\w.]*)|\\b(${words.replaceAll(" ", "|")})\\b`, "g");
const PATTERNS = {
  python: pattern("#.*", `[rbfRBF]?(?:"""[\\s\\S]*?"""|'''[\\s\\S]*?'''|"(?:\\\\.|[^"\\\\\\n])*"|'(?:\\\\.|[^'\\\\\\n])*')`, WORDS.python),
  javascript: pattern("//.*|/\\*[\\s\\S]*?\\*/", "`(?:\\\\.|[^`\\\\])*`|\"(?:\\\\.|[^\"\\\\\\n])*\"|'(?:\\\\.|[^'\\\\\\n])*'", WORDS.javascript),
};
const KINDS = ["comment", "string", "number", "keyword"] as const;

/** Tokens for each line. Strings and comments can span lines, so the code is read as a whole.
 *  shortcut: JavaScript regex literals are not recognised, so a quote inside one colours wrongly; use a real parser if that shows up. */
export function highlight(code: string[], language: Language): Token[][] {
  const lines: Token[][] = [[]];
  const add = (kind: Token[0], text: string) =>
    text.split("\n").forEach((part, i) => {
      if (i > 0) lines.push([]);
      if (part) lines.at(-1)!.push([kind, part]);
    });
  const text = code.join("\n");
  let end = 0;
  for (const m of text.matchAll(PATTERNS[language])) {
    add("", text.slice(end, m.index));
    add(KINDS[m.slice(1).findIndex((group) => group !== undefined)], m[0]);
    end = m.index + m[0].length;
  }
  add("", text.slice(end));
  return lines;
}
