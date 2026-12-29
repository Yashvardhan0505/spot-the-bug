import type { Language } from "../shared/api.ts";
import { highlight, type Token } from "./highlight.ts";

const Tokens = ({ tokens }: { tokens: Token[] }) => tokens.map(([kind, text], i) => <span key={i} className={kind && `t-${kind}`}>{text}</span>);

interface Props {
  code: string[];
  language: Language;
  picked: number | null;
  onPick: (line: number) => void;
  /** After the answer: which line was wrong, and what it should say. */
  verdict?: { faultyLine: number; fixedLine: string };
}

/** The snippet. Each line is a radio button, so arrow keys, touch and screen readers work without extra code. */
export function Code({ code, language, picked, onPick, verdict }: Props) {
  const lines = highlight(code, language);
  return (
    <fieldset className="code" disabled={verdict !== undefined}>
      <legend>Which line is wrong?</legend>
      {lines.map((tokens, i) => {
        const line = i + 1;
        const faulty = verdict?.faultyLine === line;
        const state = faulty ? "faulty" : verdict && picked === line ? "missed" : "";
        return (
          <div key={line}>
            <label className={`line ${state}`}>
              <input type="radio" name="line" required value={line} checked={picked === line} disabled={!code[i].trim()} onChange={() => onPick(line)} />
              <span className="number">{line}</span>
              <code><Tokens tokens={tokens} /></code>
              {faulty && <span className="flag">the bug</span>}
              {state === "missed" && <span className="flag">your pick</span>}
            </label>
            {faulty && (
              <div className="line fixed">
                <span className="number">{line}</span>
                <code><Tokens tokens={highlight([verdict.fixedLine], language)[0]} /></code>
                <span className="flag">the fix</span>
              </div>
            )}
          </div>
        );
      })}
    </fieldset>
  );
}
