# Putting the game online

The game is one Cloudflare Worker: it serves the page, answers the API and
keeps rounds in a D1 database. You need a Cloudflare account (check that the
free plan still covers Workers and D1 when you sign up) and Node.js 24+.

Run these in the `game` folder, one at a time:

1. `npm ci`
2. `npx wrangler login` opens the browser to sign in to Cloudflare.
3. `npx wrangler d1 create spot-the-bug` creates the database and prints its
   `database_id`. If it offers to edit the config for you, say no.
4. Put that id into `wrangler.jsonc` in place of the zeros. It isn't a
   secret, so it can be committed.
5. `npm run deploy` builds the game, creates the tables and prints the
   address, like `https://spot-the-bug.<your-name>.workers.dev`.

Then play a round on your phone and check the leaderboard.

**Updating:** `npm run deploy` again. Rounds and scores stay. New snippets
change that day's daily round for people who haven't started it, so deploy
them just after midnight UTC.

**Removing a rude name:**
`npx wrangler d1 execute DB --remote --command "UPDATE rounds SET name = NULL WHERE name = 'the name'"`

**Looking at the answers:**
`npx wrangler d1 execute DB --remote --command "SELECT snippet, COUNT(*), AVG(line_ok) FROM answers WHERE first = 1 GROUP BY snippet"`
