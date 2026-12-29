import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { BONUS_SECONDS, BUG_TYPES, type BugType, type Question, type Round, type Verdict } from "../shared/api.ts";
import { ApiError, nextQuestion, sendAnswer } from "./api.ts";
import { Code } from "./Code.tsx";

const LANGUAGE = { python: "Python", javascript: "JavaScript" };

interface Props {
  round: Round;
  onRound: (round: Round) => void;
  onLeave: () => void;
}

export function Play(props: Props) {
  // A new key per question resets the picks and the clock.
  const question = props.round.question!;
  return <Ask key={question.index} {...props} question={question} />;
}

function Ask({ round, question, onRound, onLeave }: Props & { question: Question }) {
  const [line, setLine] = useState<number | null>(null);
  const [type, setType] = useState<BugType | null>(null);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const task = useRef<HTMLHeadingElement>(null);
  const result = useRef<HTMLHeadingElement>(null);
  const last = question.index + 1 === round.total;

  // Tell keyboard and screen reader users where they are: first the task, then the verdict.
  useEffect(() => task.current?.focus({ preventScroll: true }), []);
  useEffect(() => result.current?.focus(), [verdict]);

  async function attempt(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    setBusy(false);
  }
  const goOn = async () => onRound(await nextQuestion(round.id));

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (busy) return;
    if (verdict) return void attempt(goOn);
    if (line === null || type === null) return;
    void attempt(async () => {
      try {
        setVerdict(await sendAnswer(round.id, question.index, line, type));
      } catch (e) {
        // Already answered, e.g. in another tab or because the reply got lost: carry on from where the server is.
        if (e instanceof ApiError && e.status === 409) return goOn();
        throw e;
      }
    });
  }

  return (
    <form className="play" onSubmit={submit}>
      <div className="status">
        <span>Question {question.index + 1} of {round.total}</span>
        <span>Score {verdict?.score ?? round.score}</span>
        <Clock elapsed={question.elapsed} running={!verdict} />
      </div>
      <h1 ref={task} tabIndex={-1} className="task">{question.task}</h1>
      <p className="tags"><span>{LANGUAGE[question.language]}</span> <span>{question.difficulty}</span></p>

      <Code code={question.code} language={question.language} picked={line} onPick={setLine} verdict={verdict ?? undefined} />

      {verdict ? (
        <section className="verdict">
          <h2 ref={result} tabIndex={-1}>
            {verdict.lineOk ? (verdict.typeOk ? "You got it" : "Right line, wrong kind of bug") : `The bug is on line ${verdict.faultyLine}`}
            <span className="points"> +{verdict.points}</span>
          </h2>
          <p>
            <b className="type">{verdict.bugType}</b>
            {!verdict.typeOk && <> (you said {type})</>}: {verdict.explanation}
          </p>
          <details>
            <summary>The test that proves it</summary>
            <pre tabIndex={0}>{verdict.proofTest.join("\n")}</pre>
          </details>
          <p className="source">{verdict.model ? <>Written by the AI model <b>{verdict.model}</b>.</> : "An example made for this game, not a model's answer."}</p>
        </section>
      ) : (
        <fieldset className="types">
          <legend>What kind of bug is it?</legend>
          {Object.entries(BUG_TYPES).map(([name, meaning]) => (
            <label key={name}>
              <input type="radio" name="type" required value={name} checked={type === name} onChange={() => setType(name as BugType)} />
              <span><b>{name}</b><small>{meaning}</small></span>
            </label>
          ))}
        </fieldset>
      )}

      <p role="alert" className="error">{error}</p>
      <div className="row">
      <button className="primary" disabled={busy || (!verdict && (line === null || type === null))}>
        {verdict ? (last ? "See your result" : "Next question") : "Check my answer"}
      </button>
      <button type="button" onClick={onLeave}>Leave round</button>
      </div>
      {!verdict && <p className="hint keys">Keyboard: Tab to a list, arrow keys to choose, Enter to check.</p>}
    </form>
  );
}

function Clock({ elapsed, running }: { elapsed: number; running: boolean }) {
  const [shownAt] = useState(() => performance.now() - elapsed);
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(performance.now()), 250);
    return () => clearInterval(timer);
  }, [running]);
  const seconds = Math.max(0, Math.floor((now - shownAt) / 1000));
  const left = Math.max(0, BONUS_SECONDS - seconds);
  return (
    <span className="clock" title="There is no time limit; only the speed bonus runs out">
      {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
      <meter min={0} max={BONUS_SECONDS} value={left} aria-label="Speed bonus left" />
    </span>
  );
}
