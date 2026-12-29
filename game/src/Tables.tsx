import { type ReactNode, useEffect, useState } from "react";
import type { LeaderboardRow, Mode, Rate, Stats } from "../shared/api.ts";
import { getLeaderboard, getStats } from "./api.ts";

/** Loads something once and shows it, or why it couldn't. */
function Loaded<T>({ load, children }: { load: () => Promise<T>; children: (data: T) => ReactNode }) {
  const [state, setState] = useState<{ data?: T; error?: string }>({});
  useEffect(() => {
    let current = true;
    load().then((data) => current && setState({ data }), (e: Error) => current && setState({ error: e.message }));
    return () => {
      current = false;
    };
  }, []);
  if (state.error) return <p role="alert" className="error">{state.error}</p>;
  return state.data === undefined ? <p>Loading…</p> : children(state.data);
}

export function Leaderboard({ mode }: { mode: Mode }) {
  return (
    <section>
      <h1>Leaderboard</h1>
      <nav className="row" aria-label="Which rounds">
        <a href="#leaderboard-daily" aria-current={mode === "daily" ? "page" : undefined}>Today's daily</a>
        <a href="#leaderboard-random" aria-current={mode === "random" ? "page" : undefined}>Random rounds</a>
      </nav>
      <Loaded key={mode} load={() => getLeaderboard(mode)}>
        {(rows: LeaderboardRow[]) =>
          rows.length === 0 ? <p>Nobody here yet. Finish a round and be the first.</p> : (
            <table>
              <thead><tr><th scope="col">#</th><th scope="col">Name</th><th scope="col">Score</th><th scope="col">Time</th></tr></thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i}><td>{i + 1}</td><td><bdi>{r.name}</bdi></td><td>{r.score}</td><td>{Math.floor(r.seconds / 60)}:{String(r.seconds % 60).padStart(2, "0")}</td></tr>
                ))}
              </tbody>
            </table>
          )
        }
      </Loaded>
    </section>
  );
}

const percent = (x: number) => `${Math.round(x * 100)}%`;

function Rates({ title, rows }: { title: string; rows: Rate[] }) {
  return (
    <table>
      <caption>{title}</caption>
      <thead><tr><th scope="col">Bug</th><th scope="col">Found</th><th scope="col">Answers</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.label}>
            <th scope="row">{r.label}</th>
            <td><span className="bar" style={{ "--share": percent(r.found) } as React.CSSProperties}>{percent(r.found)}</span></td>
            <td>{r.answers}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function StatsPage() {
  return (
    <section>
      <h1>Which bugs do people miss?</h1>
      <Loaded load={getStats}>
        {(s: Stats) =>
          s.answers === 0 ? <p>No answers yet. Play a round to start the numbers.</p> : (
            <>
              <p>{s.answers} answers from {s.players} {s.players === 1 ? "player" : "players"}. Only a player's first look at a snippet counts.</p>
              <Rates title="By kind of bug, hardest first" rows={s.byType} />
              <Rates title="The hardest snippets" rows={s.hardest} />
            </>
          )
        }
      </Loaded>
    </section>
  );
}
