import { readdirSync, readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

interface Secret { faulty_line: number; fixed_line: string; bug_type: string; explanation: string }
const folder = new URL("../../snippets/", import.meta.url);
const SECRETS = new Map<string, Secret>( // the code as shown -> its answer
  readdirSync(folder).map((name) => {
    const s = JSON.parse(readFileSync(new URL(name, folder), "utf8"));
    return [s.public.code.join("\n"), s.secret];
  }),
);

async function accessible(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes[0].html}`)).toEqual([]);
}
/** The answer to the question on screen, looked up by its code. */
async function answerOf(page: Page): Promise<Secret> {
  const lines = await page.locator(".line code").allTextContents();
  const secret = SECRETS.get(lines.join("\n"));
  if (!secret) throw new Error(`unknown snippet:\n${lines.join("\n")}`);
  return secret;
}
const noSideways = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);

test("a full round, then the leaderboard", async ({ page }, info) => {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  const served: string[] = [];
  page.on("response", async (r) => {
    if (/\/api\/rounds(\/[^/]+\/next)?$/.test(r.url())) served.push(await r.text());
  });

  await page.goto("/");
  await accessible(page);
  await page.getByRole("button", { name: "Today's daily round" }).click();
  for (let i = 1; i <= 10; i++) {
    await expect(page.getByText(`Question ${i} of 10`)).toBeVisible();
    const s = await answerOf(page);
    expect(served.join("")).not.toContain(JSON.stringify(s.explanation).slice(1, -1));
    const wrong = i === 2; // miss one on purpose
    await page.locator(`input[name=line][value="${wrong && s.faulty_line === 1 ? 2 : wrong ? 1 : s.faulty_line}"]`).check();
    await page.locator(`input[name=type][value="${s.bug_type}"]`).check();
    if (i === 1) await accessible(page);
    await page.getByRole("button", { name: "Check my answer" }).click();
    await expect(page.getByRole("heading", { level: 2 })).toContainText(wrong ? "The bug is on line" : "You got it");
    await expect(page.getByText(s.explanation)).toBeVisible();
    await expect(page.locator(".fixed code")).toHaveText(s.fixed_line);
    if (i <= 2) await accessible(page);
    expect(await noSideways(page)).toBe(true);
    await page.getByRole("button", { name: i === 10 ? "See your result" : "Next question" }).click();
  }
  await expect(page.getByRole("heading", { name: "You found 9 of 10 bugs" })).toBeVisible();
  await expect(page.locator(".card")).toContainText("🟥");
  await accessible(page);

  const name = `Tester ${info.project.name}`;
  await page.getByLabel("Name for the leaderboard").fill(name);
  await page.getByRole("button", { name: "Save" }).click();
  await page.getByRole("link", { name: "See the leaderboard" }).click();
  await expect(page.getByRole("cell", { name }).first()).toBeVisible();
  await accessible(page);
  await page.getByRole("link", { name: "Stats" }).click();
  await expect(page.getByRole("heading", { name: "Which bugs do people miss?" })).toBeVisible();
  await expect(page.getByText("By kind of bug")).toBeVisible();
  await accessible(page);
  expect(await noSideways(page)).toBe(true);

  // One daily round a day: starting it again shows the finished one.
  await page.getByRole("link", { name: "Spot the Bug" }).click();
  await page.getByRole("button", { name: "Today's daily round" }).click();
  await expect(page.getByRole("heading", { name: "You found 9 of 10 bugs" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("a question can be played with the keyboard alone, and survives a reload", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Random round" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Question 1 of 10")).toBeVisible();
  const task = await page.getByRole("heading", { level: 1 }).textContent();
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(task!);

  const s = await answerOf(page);
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Space");
  const chosen = () => page.locator("input[name=line]:checked").getAttribute("value");
  for (let i = 0; i < 30 && (await chosen()) !== String(s.faulty_line); i++) await page.keyboard.press("ArrowDown");
  expect(await chosen()).toBe(String(s.faulty_line));
  await page.keyboard.press("Tab");
  await page.keyboard.press("Space");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 2 })).toContainText(/\+[12]\d\d/);
  await expect(page.getByRole("heading", { level: 2 })).toBeFocused();
});

test("losing the connection keeps the picks and says what to do", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Random round" }).click();
  await page.locator("input[name=line]:enabled").first().check();
  await page.locator("input[name=type]").first().check();
  await page.route("**/api/**", (route) => route.abort());
  await page.getByRole("button", { name: "Check my answer" }).click();
  await expect(page.getByRole("alert")).toContainText("No connection");
  await page.unroute("**/api/**");
  await page.getByRole("button", { name: "Check my answer" }).click();
  await expect(page.getByRole("heading", { level: 2 })).toBeVisible();
});

test("a look at the leaderboard keeps the clock, the picks and the verdict; leaving goes home", async ({ page }) => {
  await page.clock.install();
  await page.goto("/");
  await page.getByRole("button", { name: "Random round" }).click();
  await page.locator("input[name=line]:enabled").first().check();
  await page.clock.fastForward(20_000);
  await expect(page.locator(".clock")).toContainText(/0:2\d/);
  await page.getByRole("link", { name: "Leaderboard" }).click();
  await expect(page.getByRole("heading", { name: "Leaderboard" })).toBeVisible();
  await expect(page.locator(".clock")).toBeHidden();
  await page.getByRole("link", { name: "Spot the Bug" }).click();
  await expect(page.locator(".clock")).toContainText(/0:2\d/);
  await expect(page.locator("input[name=line]:checked")).toHaveCount(1);
  await page.locator("input[name=type]").first().check();
  await page.getByRole("button", { name: "Check my answer" }).click();
  await expect(page.locator(".verdict")).toBeVisible();
  await page.getByRole("link", { name: "Stats" }).click();
  await page.goBack();
  await expect(page.locator(".verdict")).toBeVisible();
  await page.getByRole("button", { name: "Leave round" }).click();
  await expect(page.getByRole("button", { name: "Random round" })).toBeVisible();
});

test("a reload without a connection doesn't lose the round", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Random round" }).click();
  const task = await page.locator(".task").textContent();
  await page.route("**/api/**", (route) => route.abort());
  await page.reload();
  await expect(page.getByRole("alert")).toContainText("Your round is saved");
  await page.unroute("**/api/**");
  await page.reload();
  await expect(page.locator(".task")).toHaveText(task!);
});

test("dark mode is readable too", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  await accessible(page);
  await page.getByRole("button", { name: "Random round" }).click();
  await page.locator("input[name=line]:enabled").first().check();
  await page.locator("input[name=type]").first().check();
  await accessible(page);
  await page.getByRole("button", { name: "Check my answer" }).click();
  await expect(page.getByRole("heading", { level: 2 })).toBeVisible();
  await accessible(page);
});
