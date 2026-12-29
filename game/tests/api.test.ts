// The API against a real local D1 database (no network, no account).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, beforeEach, test } from "node:test";
import { getPlatformProxy } from "wrangler";
import type { Round, Stats, Verdict } from "../shared/api.ts";
import worker, { type Env } from "../worker/index.ts";
import { BY_ID, SNIPPETS } from "../worker/snippets.ts";

let env: Env;
let dispose: () => Promise<void>;
let allowed = true;

before(async () => {
  const proxy = await getPlatformProxy<Env>({ persist: false });
  dispose = proxy.dispose;
  env = { DB: proxy.env.DB, LIMIT: { limit: async () => ({ success: allowed }) } as RateLimit };
  const sql = readFileSync(new URL("../migrations/0001_init.sql", import.meta.url), "utf8").replace(/--.*$/gm, "");
  await env.DB.batch(sql.split(";").filter((s) => s.trim()).map((s) => env.DB.prepare(s)));
});
after(() => dispose());
beforeEach(async () => {
  allowed = true;
  await env.DB.batch([env.DB.prepare("DELETE FROM answers"), env.DB.prepare("DELETE FROM rounds")]);
});

async function call<T>(method: string, path: string, data?: unknown): Promise<{ status: number; data: T; text: string }> {
  const body = data === undefined ? undefined : typeof data === "string" ? data : JSON.stringify(data);
  const request = new Request(`http://game.test/api/${path}`, { method, body });
  const response = await worker.fetch(request as never, env);
  const text = await response.text();
  return { status: response.status, data: JSON.parse(text), text };
}
const start = async (mode = "random", player: string = crypto.randomUUID()) =>
  (await call<Round>("POST", "rounds", { mode, player })).data;
const secretOf = async (id: string, index: number) => {
  const row = await env.DB.prepare("SELECT snippets FROM rounds WHERE id = ?").bind(id).first<{ snippets: string }>();
  return BY_ID.get(JSON.parse(row!.snippets)[index])!.secret;
};
async function play(round: Round, right = true) {
  for (let index = round.question!.index; index < round.total; index++) {
    const s = await secretOf(round.id, index);
    const line = right ? s.faulty_line : s.faulty_line === 1 ? 2 : 1;
    const r = await call<Verdict>("POST", `rounds/${round.id}/answer`, { index, line, bugType: s.bug_type });
    assert.equal(r.status, 200, r.text);
    await call("POST", `rounds/${round.id}/next`);
  }
  return (await call<Round>("POST", `rounds/${round.id}/next`)).data;
}

test("a full round: ten different questions, points add up, then it is finished", async () => {
  const round = await start();
  assert.equal(round.total, 10);
  const done = await play(round);
  assert.equal(done.question, null);
  assert.equal(done.marks.length, 10);
  assert.ok(done.marks.every((m) => m.lineOk && m.typeOk));
  assert.equal(done.score, done.marks.reduce((sum, m) => sum + m.points, 0));
  assert.ok(done.score > 1900 && done.score <= 2000);
  const row = await env.DB.prepare("SELECT snippets FROM rounds").first<{ snippets: string }>();
  assert.equal(new Set(JSON.parse(row!.snippets)).size, 10);
});

test("a question never carries the answer", async () => {
  for (let i = 0; i < 10; i++) {
    const { data, text } = await call<Round>("POST", "rounds", { mode: "random", player: crypto.randomUUID() });
    const s = await secretOf(data.id, 0);
    assert.deepEqual(Object.keys(data.question!).sort(), ["code", "difficulty", "elapsed", "index", "language", "task"]);
    for (const hidden of [s.fixed_line.trim(), s.explanation, s.proof_test.at(-1)!]) {
      assert.ok(!text.includes(JSON.stringify(hidden).slice(1, -1)), `leaked: ${hidden}`);
    }
  }
});

test("a wrong line scores nothing; the verdict explains the bug", async () => {
  const round = await start();
  const s = await secretOf(round.id, 0);
  const { data } = await call<Verdict>("POST", `rounds/${round.id}/answer`,
    { index: 0, line: s.faulty_line === 1 ? 2 : 1, bugType: s.bug_type });
  assert.deepEqual([data.lineOk, data.typeOk, data.points], [false, true, 0]);
  assert.deepEqual([data.faultyLine, data.fixedLine, data.explanation], [s.faulty_line, s.fixed_line, s.explanation]);
});

test("a question can be answered once, even by two answers at the same moment", async () => {
  const round = await start();
  const s = await secretOf(round.id, 0);
  const good = { index: 0, line: s.faulty_line, bugType: s.bug_type };
  const both = await Promise.all([1, 2].map(() => call<Verdict>("POST", `rounds/${round.id}/answer`, good)));
  assert.deepEqual(both.map((r) => r.status).sort(), [200, 409]);
  const after = (await call<Round>("POST", `rounds/${round.id}/next`)).data;
  assert.equal(after.question!.index, 1);
  assert.equal(after.score, after.marks[0].points);
  assert.equal((await call("POST", `rounds/${round.id}/answer`, good)).status, 409);
});

test("the next question can't be answered before it is shown, and reloading doesn't restart the clock", async () => {
  const round = await start();
  await call("POST", `rounds/${round.id}/answer`, { index: 0, line: 1, bugType: "logic" });
  assert.equal((await call("POST", `rounds/${round.id}/answer`, { index: 1, line: 1, bugType: "logic" })).status, 409);
  await call("POST", `rounds/${round.id}/next`);
  await env.DB.prepare("UPDATE rounds SET served_at = served_at - 30000").run();
  const again = (await call<Round>("POST", `rounds/${round.id}/next`)).data;
  assert.ok(again.question!.elapsed >= 30000);
});

test("everyone gets the same daily round, once a day each", async () => {
  const me = crypto.randomUUID();
  const mine = await start("daily", me);
  const theirs = await start("daily");
  assert.deepEqual(mine.question!.code, theirs.question!.code);
  assert.equal((await start("daily", me)).id, mine.id);
  await play(mine);
  const again = await start("daily", me);
  assert.deepEqual([again.id, again.question], [mine.id, null]);
});

test("leaderboard: finished rounds with a name, best first", async () => {
  const [good, bad] = [await start("daily"), await start("daily")];
  assert.equal((await call("POST", `rounds/${good.id}/name`, { name: "Too early" })).status, 409);
  await play(bad, false);
  const best = await play(good);
  assert.equal((await call("POST", `rounds/${bad.id}/name`, { name: "Zoë" })).status, 200);
  assert.equal((await call<{ name: string }>("POST", `rounds/${good.id}/name`, { name: "  Ada   L. " })).data.name, "Ada L.");
  assert.equal((await call("POST", `rounds/${good.id}/name`, { name: "Again" })).status, 409);
  const { data } = await call<{ name: string; score: number }[]>("GET", "leaderboard?mode=daily");
  assert.deepEqual(data.map((r) => [r.name, r.score]), [["Ada L.", best.score], ["Zoë", 0]]);
  assert.deepEqual((await call("GET", "leaderboard?mode=random")).data, []);
  await env.DB.prepare("UPDATE rounds SET day = '2000-01-01'").run();
  assert.deepEqual((await call("GET", "leaderboard?mode=daily")).data, []);
});

test("bad names are refused", async () => {
  const round = await start();
  await play(round);
  for (const name of ["", "   ", "x".repeat(21), "<b>", "a\u202Eb", "a\u200Bb", 5, null]) {
    assert.equal((await call("POST", `rounds/${round.id}/name`, { name })).status, 400, String(name));
  }
});

test("stats count only a player's first answer to each snippet", async () => {
  const me = crypto.randomUUID();
  const first = await start("daily", me);
  await play(first, false);
  await env.DB.prepare("UPDATE rounds SET day = '2000-01-01'").run(); // so the same ten can be played again
  await play(await start("daily", me), true);
  const { data } = await call<Stats>("GET", "stats");
  assert.deepEqual([data.players, data.answers], [1, 10]);
  assert.ok(data.byType.every((t) => t.found === 0));
  assert.equal(data.hardest.length, 5);
});

test("bad requests get a clear error, never a crash", async () => {
  const round = await start();
  const answer = `rounds/${round.id}/answer`;
  const none = crypto.randomUUID();
  const cases: [string, string, unknown, number][] = [
    ["POST", "rounds", { mode: "x", player: none }, 400],
    ["POST", "rounds", { mode: "random", player: "me" }, 400],
    ["POST", "rounds", "not json", 400],
    ["POST", "rounds", "[]", 400],
    ["POST", "rounds", "x".repeat(2000), 413],
    ["POST", answer, { index: 0, line: 0, bugType: "logic" }, 400],
    ["POST", answer, { index: 0, line: 99, bugType: "logic" }, 400],
    ["POST", answer, { index: 0, line: 1.5, bugType: "logic" }, 400],
    ["POST", answer, { index: 0, line: 1, bugType: "toString" }, 400],
    ["POST", answer, { index: 5, line: 1, bugType: "logic" }, 409],
    ["POST", `rounds/${none}/next`, undefined, 404],
    ["POST", `rounds/${none}/name`, { name: "x" }, 404],
    ["GET", "leaderboard?mode=x", undefined, 400],
    ["GET", "nothing", undefined, 404],
    ["GET", "rounds", undefined, 404],
  ];
  for (const [method, path, data, status] of cases) {
    const r = await call<{ error: string }>(method, path, data);
    assert.equal(r.status, status, `${method} ${path} ${JSON.stringify(data)?.slice(0, 60)}`);
    assert.ok(r.data.error);
  }
});

test("over the rate limit is a 429", async () => {
  allowed = false;
  assert.equal((await call("GET", "stats")).status, 429);
});

test("there are enough snippets for a round, and every bug type appears", () => {
  assert.ok(SNIPPETS.length >= 10);
  assert.equal(new Set(SNIPPETS.map((s) => s.secret.bug_type)).size, 6);
});
