// Collects ../snippets/*.json into one file for the server. Only worker/ may import it: it holds the answers.
import { readdirSync, readFileSync, writeFileSync } from "node:fs";

const folder = new URL("../../snippets/", import.meta.url);
const snippets = readdirSync(folder)
  .filter((name) => name.endsWith(".json"))
  .sort()
  .map((name) => JSON.parse(readFileSync(new URL(name, folder), "utf8")));
writeFileSync(new URL("../worker/snippets.json", import.meta.url), JSON.stringify(snippets));
console.log(`${snippets.length} snippets bundled for the server`);
