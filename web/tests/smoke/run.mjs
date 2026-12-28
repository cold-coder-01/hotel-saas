// Smoke tests of the running web app against a seeded tenant (see CLAUDE.md, "Smoke tests").
//   npm run smoke                 all suites
//   npm run smoke -- reservations one suite (staff, admin, reservations)
// Needs a production build served by `npm start` (Server Action ids come from .next), and
// ODOO_URL, ODOO_GATEWAY_KEY and the SMOKE_* variables (web/.env.example).
import * as admin from "./admin.mjs";
import { createHarness } from "./lib.mjs";
import * as reservations from "./reservations.mjs";
import * as staff from "./staff.mjs";

const SUITES = [staff, admin, reservations];
const wanted = process.argv.slice(2);
const unknown = wanted.filter((name) => !SUITES.some((suite) => suite.name === name));
if (unknown.length) {
  console.error(`Unknown suite: ${unknown.join(", ")}. Suites: ${SUITES.map((s) => s.name).join(", ")}`);
  process.exit(2);
}

const t = createHarness();
try {
  await t.watchSeededIdNumbers();
  for (const suite of SUITES.filter((s) => wanted.length === 0 || wanted.includes(s.name))) {
    console.log(`\n### ${suite.name}`);
    await suite.run(t);
  }
  console.log("\n### guest ID data");
  t.checkNoIdData();
} finally {
  await t.close();
}

const { passes, failures } = t.stats();
console.log(failures ? `\n${failures} FAILED, ${passes} passed` : `\nALL PASSED (${passes} checks)`);
process.exit(failures ? 1 : 0);
