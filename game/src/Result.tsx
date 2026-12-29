import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { MAX_POINTS, NAME_LENGTH, type Round } from "../shared/api.ts";
import { sendName } from "./api.ts";
import { shareText } from "./share.ts";

export function Result({ round, onRound, onAgain }: { round: Round; onRound: (round: Round) => void; onAgain: () => void }) {
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [shared, setShared] = useState("");
  const [busy, setBusy] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => title.current?.focus(), []);
  const text = shareText(round, location.origin);
  const found = round.marks.filter((m) => m.lineOk).length;

  async function save(event: SubmitEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      onRound({ ...round, ...(await sendName(round.id, name)) });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    setBusy(false);
  }

  async function share() {
    try {
      // Phones get their share sheet; everywhere else the text is copied.
      if (navigator.share && matchMedia("(pointer: coarse)").matches) await navigator.share({ text });
      else {
        await navigator.clipboard.writeText(text);
        setShared("Copied. Paste it anywhere.");
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") setShared("Couldn't share it. Select the text above and copy it.");
    }
  }

  return (
    <section>
      <h1 ref={title} tabIndex={-1}>You found {found} of {round.total} bugs</h1>
      <p className="big">{round.score} <small>of {round.total * MAX_POINTS} points</small></p>
      <pre className="card" aria-label="Your result to share">{text}</pre>
      <p className="hint">Green: line and bug type. Yellow: only the line. Red: missed.</p>
      <div className="row">
        <button className="primary" onClick={share}>Share result</button>
        <button onClick={onAgain}>Play a random round</button>
      </div>
      <p role="status">{shared}</p>

      {round.name ? (
        <p>You're on the board as <b>{round.name}</b>. <a href={`#leaderboard-${round.mode}`}>See the leaderboard</a></p>
      ) : (
        <form className="row" onSubmit={save}>
          <label>
            Name for the leaderboard
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={NAME_LENGTH} required autoComplete="nickname" />
          </label>
          <button disabled={busy}>Save</button>
          <p role="alert" className="error">{error}</p>
        </form>
      )}
      {round.mode === "daily" && <p className="hint">The next daily round starts at midnight UTC.</p>}
    </section>
  );
}
