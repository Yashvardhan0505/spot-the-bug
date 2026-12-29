import { useEffect, useState } from "react";
import { BONUS_SECONDS, type Mode, type Round } from "../shared/api.ts";
import { nextQuestion, startRound } from "./api.ts";
import { Play } from "./Play.tsx";
import { Result } from "./Result.tsx";
import { Leaderboard, StatsPage } from "./Tables.tsx";

const SAVED = "round"; // sessionStorage: lets a reload continue the round
const store = {
  get: () => { try { return sessionStorage.getItem(SAVED); } catch { return null; } },
  set: (id: string | null) => {
    try {
      if (id) sessionStorage.setItem(SAVED, id);
      else sessionStorage.removeItem(SAVED);
    } catch { /* storage is blocked: only reloading loses the round */ }
  },
};

export function App() {
  const [page, setPage] = useState(location.hash.slice(1));
  const [round, setRoundState] = useState<Round | null>(null);
  const [resuming, setResuming] = useState(() => store.get() !== null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function setRound(next: Round | null) {
    store.set(next?.id ?? null);
    setRoundState(next);
    scrollTo(0, 0);
  }

  useEffect(() => {
    const read = () => setPage(location.hash.slice(1));
    addEventListener("hashchange", read);
    const id = store.get();
    if (id) nextQuestion(id).then(setRoundState, () => store.set(null)).finally(() => setResuming(false));
    return () => removeEventListener("hashchange", read);
  }, []);

  async function start(mode: Mode) {
    setBusy(true);
    setError("");
    try {
      setRound(await startRound(mode));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    setBusy(false);
  }

  return (
    <>
      <header>
        <a href="#" className="logo" onClick={() => round && !round.question && setRound(null)}>Spot the Bug</a>
        <nav aria-label="Pages"><a href="#leaderboard-daily">Leaderboard</a> <a href="#stats">Stats</a></nav>
      </header>
      <main>{content()}</main>
      <footer>
        <a href="https://github.com/Yashvardhan0505/spot-the-bug">Source on GitHub</a>. The game keeps a random id in your browser and your answers; nothing else about you.
      </footer>
    </>
  );

  function content() {
    if (page.startsWith("leaderboard")) return <Leaderboard mode={page.endsWith("random") ? "random" : "daily"} />;
    if (page === "stats") return <StatsPage />;
    if (resuming) return <p>Loading…</p>;
    if (round?.question) return <Play round={round} onRound={setRound} />;
    if (round) {
      return (
        <>
          <Result round={round} onRound={setRound} onAgain={() => start("random")} />
          <p role="alert" className="error">{error}</p>
        </>
      );
    }
    return (
      <section className="home">
        <h1>AI wrote this code. One line is wrong.</h1>
        <p>Ten short snippets, Python and JavaScript. Click the faulty line, name the kind of bug, and see the test that proves it. Most are real answers from AI models; a few are examples made for the game.</p>
        <div className="row">
          <button className="primary" disabled={busy} onClick={() => start("daily")}>Today's daily round</button>
          <button disabled={busy} onClick={() => start("random")}>Random round</button>
        </div>
        <p role="alert" className="error">{error}</p>
        <ul>
          <li>The right line is 100 points, plus 50 for the right kind of bug.</li>
          <li>Up to 50 more for speed. The bonus runs out after {BONUS_SECONDS} seconds; then take all the time you like.</li>
          <li>The daily round is the same for everyone, one try a day.</li>
        </ul>
      </section>
    );
  }
}
