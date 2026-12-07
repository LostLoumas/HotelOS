// Local PostgreSQL for machines without Docker. Development and tests only.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import EmbeddedPostgres from "embedded-postgres";

const dataDir = join(fileURLToPath(new URL(".", import.meta.url)), "data");
const pg = new EmbeddedPostgres({
  databaseDir: dataDir,
  user: "hotelos",
  password: "hotelos",
  port: Number(process.env.PGPORT ?? 54329),
  persistent: true,
  initdbFlags: ["--encoding=UTF8", "--locale=C"],
  postgresFlags: ["-c", "listen_addresses=127.0.0.1"],
});

if (!existsSync(join(dataDir, "PG_VERSION"))) await pg.initialise();
await pg.start();
try {
  await pg.createDatabase("hotelos");
} catch (error) {
  if (!String(error).includes("already exists")) throw error;
}
console.log("PostgreSQL ready on 127.0.0.1");

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, async () => {
    await pg.stop();
    process.exit(0);
  });
}
