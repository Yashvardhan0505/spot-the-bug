import assert from "node:assert/strict";
import { test } from "node:test";
import { MAX_PER_TYPE, pick, ROUND_LENGTH, seeded } from "../worker/pick.ts";
import { score } from "../worker/scoring.ts";
import { SNIPPETS } from "../worker/snippets.ts";

test("scoring", () => {
  assert.equal(score(true, true, 0).points, 200);
  assert.equal(score(true, false, 0).points, 150);
  assert.equal(score(true, true, 30_000).points, 175);
  assert.equal(score(true, true, 60_000).points, 150);
  assert.equal(score(true, true, 9_999_999).points, 150);
  assert.equal(score(true, true, -5).points, 200); // a server clock that jumped back
  assert.equal(score(false, true, 0).points, 0);
});

test("the daily pick is the same for a day, different across days, easiest first", () => {
  const ids = (day: string) => pick(SNIPPETS, seeded(day)).map((s) => s.id);
  assert.deepEqual(ids("2026-12-29"), ids("2026-12-29"));
  const week = new Set(Array.from({ length: 7 }, (_, d) => ids(`2027-01-0${d + 1}`).join()));
  assert.equal(week.size, 7);
  const order = pick(SNIPPETS, Math.random).map((s) => ["easy", "medium", "hard"].indexOf(s.public.difficulty));
  assert.deepEqual(order, order.toSorted());
});

test("a round mixes the bug types, and is still full when it can't", () => {
  for (let i = 0; i < 300; i++) {
    const types = pick(SNIPPETS, Math.random).map((s) => s.secret.bug_type);
    assert.equal(types.length, ROUND_LENGTH);
    for (const type of types) assert.ok(types.filter((t) => t === type).length <= MAX_PER_TYPE, types.join());
  }
  const oneType = Array.from({ length: 12 }, () => SNIPPETS[0]);
  assert.equal(pick(oneType, Math.random).length, ROUND_LENGTH);
});

test("seeded numbers are spread over 0 to 1", () => {
  const random = seeded("x");
  const mean = Array.from({ length: 5000 }, random).reduce((a, b) => a + b) / 5000;
  assert.ok(mean > 0.47 && mean < 0.53, String(mean));
});
