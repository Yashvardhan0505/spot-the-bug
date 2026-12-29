// The game's API. Answers live only here: a question carries `public` fields, and `secret` ones leave
// the server only in the verdict, after the player has answered.
import { BUG_TYPES, NAME_LENGTH, type BugType, type LeaderboardRow, type Mark, type Mode, type Rate, type Round,
  type Stats, type Verdict } from "../shared/api.ts";
import { pick, seeded } from "./pick.ts";
import { score } from "./scoring.ts";
import { BY_ID, SNIPPETS, type Snippet } from "./snippets.ts";

export interface Env {
  DB: D1Database;
  LIMIT: RateLimit;
}

interface RoundRow {
  id: string;
  player: string;
  mode: Mode;
  day: string;
  snippets: string;
  position: number;
  served_at: number | null;
  score: number;
  finished_at: number | null;
  name: string | null;
}

class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const MAX_BODY = 1000; // characters

export default {
  async fetch(request, env): Promise<Response> {
    try {
      const { success } = await env.LIMIT.limit({ key: request.headers.get("CF-Connecting-IP") ?? "local" });
      if (!success) throw new ApiError(429, "Too many requests. Wait a minute and try again.");
      return json(await route(request, env.DB));
    } catch (e) {
      if (e instanceof ApiError) return json({ error: e.message }, e.status);
      console.error(e);
      return json({ error: "Something went wrong on the server. Try again." }, 500);
    }
  },
} satisfies ExportedHandler<Env>;

function json(data: unknown, status = 200): Response {
  return Response.json(data, { status, headers: { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });
}

async function route(request: Request, db: D1Database): Promise<unknown> {
  const url = new URL(request.url);
  const [, , resource, id, action, ...rest] = url.pathname.split("/"); // "/api/rounds/<id>/answer"
  const call = `${request.method} ${resource}${action ? `/${action}` : ""}`;
  if (rest.length === 0) {
    if (call === "GET leaderboard" && !id) return leaderboard(db, url.searchParams.get("mode"));
    if (call === "GET stats" && !id) return stats(db);
    if (call === "POST rounds" && !id) return start(db, await body(request));
    if (id && UUID.test(id)) {
      if (call === "POST rounds/next") return next(db, id);
      if (call === "POST rounds/answer") return answer(db, id, await body(request));
      if (call === "POST rounds/name") return setName(db, id, await body(request));
    }
  }
  throw new ApiError(404, "No such page.");
}

async function body(request: Request): Promise<Record<string, unknown>> {
  if (Number(request.headers.get("Content-Length") ?? 0) > MAX_BODY) throw new ApiError(413, "That request is too long.");
  const text = await request.text();
  if (text.length > MAX_BODY) throw new ApiError(413, "That request is too long.");
  try {
    const data = JSON.parse(text);
    if (typeof data === "object" && data !== null && !Array.isArray(data)) return data;
  } catch {
    // fall through to the error below
  }
  throw new ApiError(400, "The request must be a JSON object.");
}

const today = () => new Date().toISOString().slice(0, 10);

async function start(db: D1Database, { mode, player }: Record<string, unknown>): Promise<Round> {
  if (mode !== "daily" && mode !== "random") throw new ApiError(400, "mode must be daily or random.");
  if (typeof player !== "string" || !UUID.test(player)) throw new ApiError(400, "player must be a UUID.");
  const day = today();
  const chosen = pick(SNIPPETS, mode === "daily" ? seeded(day) : Math.random);
  const id = crypto.randomUUID();
  // A second daily round on the same day is ignored by the unique index, and the first one continues instead.
  await db
    .prepare("INSERT OR IGNORE INTO rounds (id, player, mode, day, snippets) VALUES (?, ?, ?, ?, ?)")
    .bind(id, player, mode, day, JSON.stringify(chosen.map((s) => s.id)))
    .run();
  if (mode === "random") return next(db, id);
  const row = await db
    .prepare("SELECT id FROM rounds WHERE player = ? AND day = ? AND mode = 'daily'")
    .bind(player, day)
    .first<{ id: string }>();
  return next(db, row!.id);
}

async function load(db: D1Database, id: string): Promise<{ row: RoundRow; ids: string[] }> {
  const row = await db.prepare("SELECT * FROM rounds WHERE id = ?").bind(id).first<RoundRow>();
  if (!row) throw new ApiError(404, "That round doesn't exist.");
  return { row, ids: JSON.parse(row.snippets) };
}

function snippetAt(ids: string[], position: number): Snippet {
  const snippet = BY_ID.get(ids[position]);
  if (!snippet) throw new ApiError(410, "This round uses a snippet that was removed. Start a new round.");
  return snippet;
}

/** The round as it stands, with the current question. The clock starts the first time a question is asked for. */
async function next(db: D1Database, id: string): Promise<Round> {
  await db
    .prepare("UPDATE rounds SET served_at = ? WHERE id = ? AND served_at IS NULL AND finished_at IS NULL")
    .bind(Date.now(), id)
    .run();
  const { row, ids } = await load(db, id);
  const { results } = await db
    .prepare("SELECT line_ok, type_ok, points FROM answers WHERE round_id = ? ORDER BY position")
    .bind(id)
    .all<{ line_ok: number; type_ok: number; points: number }>();
  const marks: Mark[] = results.map((a) => ({ lineOk: !!a.line_ok, typeOk: !!a.type_ok, points: a.points }));
  let question: Round["question"] = null;
  if (row.finished_at === null) {
    const { language, difficulty, task, code } = snippetAt(ids, row.position).public;
    question = { index: row.position, language, difficulty, task, code, elapsed: Date.now() - (row.served_at ?? Date.now()) };
  }
  return { id, mode: row.mode, day: row.day, total: ids.length, score: row.score, marks, name: row.name, question };
}

async function answer(db: D1Database, id: string, { index, line, bugType }: Record<string, unknown>): Promise<Verdict> {
  const { row, ids } = await load(db, id);
  if (row.finished_at !== null || row.served_at === null || index !== row.position) {
    throw new ApiError(409, "That question isn't open.");
  }
  const { public: shown, secret } = snippetAt(ids, row.position);
  if (!Number.isInteger(line) || (line as number) < 1 || (line as number) > shown.code.length) {
    throw new ApiError(400, "line must be a line number of the code.");
  }
  if (typeof bugType !== "string" || !Object.hasOwn(BUG_TYPES, bugType)) throw new ApiError(400, "Unknown bug type.");
  const now = Date.now();
  const ms = now - row.served_at;
  const mark = score(line === secret.faulty_line, bugType === secret.bug_type, ms);
  try {
    // One transaction. A second answer to the same question breaks the primary key, so nothing is counted twice.
    await db.batch([
      db
        .prepare(
          `INSERT INTO answers (round_id, position, player, snippet, line, bug_type, line_ok, type_ok, points, ms, first)
           VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10,
                   NOT EXISTS (SELECT 1 FROM answers WHERE player = ?3 AND snippet = ?4))`,
        )
        .bind(id, row.position, row.player, ids[row.position], line, bugType, +mark.lineOk, +mark.typeOk, mark.points, ms),
      db
        .prepare("UPDATE rounds SET position = position + 1, score = score + ?, served_at = NULL, finished_at = ? WHERE id = ?")
        .bind(mark.points, row.position + 1 === ids.length ? now : null, id),
    ]);
  } catch (e) {
    if (String(e).includes("UNIQUE")) throw new ApiError(409, "That question is already answered.");
    throw e;
  }
  const { model } = secret.source;
  return {
    ...mark,
    score: row.score + mark.points,
    faultyLine: secret.faulty_line,
    fixedLine: secret.fixed_line,
    bugType: secret.bug_type,
    explanation: secret.explanation,
    proofTest: secret.proof_test,
    model: model === "hand-written" ? null : model.replace(/^[^:]*:/, "").replace(/^.*\//, ""),
  };
}

async function setName(db: D1Database, id: string, { name }: Record<string, unknown>): Promise<{ name: string }> {
  const clean = typeof name === "string" ? name.normalize("NFC").trim().replace(/\s+/g, " ") : "";
  // Letters of any alphabet, digits and a little punctuation; no invisible or right-to-left control characters.
  if (![...clean].length || [...clean].length > NAME_LENGTH || !/^[\p{L}\p{M}\p{N} ._-]+$/u.test(clean)) {
    throw new ApiError(400, `Use 1 to ${NAME_LENGTH} letters, digits, spaces, dots, dashes or underscores.`);
  }
  await load(db, id);
  const { meta } = await db
    .prepare("UPDATE rounds SET name = ? WHERE id = ? AND finished_at IS NOT NULL AND name IS NULL")
    .bind(clean, id)
    .run();
  if (!meta.changes) throw new ApiError(409, "This round isn't finished, or already has a name.");
  return { name: clean };
}

/** Today's best daily rounds, or the best random rounds ever. */
async function leaderboard(db: D1Database, mode: string | null): Promise<LeaderboardRow[]> {
  if (mode !== "daily" && mode !== "random") throw new ApiError(400, "mode must be daily or random.");
  const { results } = await db
    .prepare(
      `SELECT name, score, (SELECT CAST(ROUND(SUM(ms) / 1000.0) AS INTEGER) FROM answers WHERE round_id = rounds.id) AS seconds
       FROM rounds WHERE name IS NOT NULL AND mode = ?1 AND (?1 = 'random' OR day = ?2)
       ORDER BY score DESC, seconds, finished_at LIMIT 20`,
    )
    .bind(mode, today())
    .all<LeaderboardRow>();
  return results;
}

/** How often players find each bug at first sight. shortcut: reads every first answer; cache it past ~10,000 a day. */
async function stats(db: D1Database): Promise<Stats> {
  const [groups, players] = await db.batch<Record<string, number | string>>([
    db.prepare("SELECT snippet, COUNT(*) AS n, SUM(line_ok) AS ok FROM answers WHERE first = 1 GROUP BY snippet"),
    db.prepare("SELECT COUNT(DISTINCT player) AS n FROM answers"),
  ]);
  const types = new Map<BugType, { n: number; ok: number }>();
  const bugs: Rate[] = [];
  let answers = 0;
  for (const g of groups.results) {
    const snippet = BY_ID.get(String(g.snippet));
    if (!snippet) continue;
    const [n, ok] = [Number(g.n), Number(g.ok)];
    answers += n;
    bugs.push({ label: snippet.public.task, answers: n, found: ok / n });
    const t = types.get(snippet.secret.bug_type) ?? { n: 0, ok: 0 };
    types.set(snippet.secret.bug_type, { n: t.n + n, ok: t.ok + ok });
  }
  const hardestFirst = (a: Rate, b: Rate) => a.found - b.found || b.answers - a.answers;
  return {
    players: Number(players.results[0].n),
    answers,
    byType: [...types].map(([label, { n, ok }]) => ({ label, answers: n, found: ok / n })).sort(hardestFirst),
    hardest: bugs.sort(hardestFirst).slice(0, 5),
  };
}
