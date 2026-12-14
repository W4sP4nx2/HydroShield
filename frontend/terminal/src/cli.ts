import { createInterface } from "node:readline";
import { stdin, stdout } from "node:process";
import { execute, help } from "./commands.js";
import { adviceConfig } from "./config.js";
import { openRouter } from "./agent.js";

async function main() {
  const config = adviceConfig(process.env);
  const suggest = config ? openRouter(config) : undefined;
  const terminal = Boolean(stdin.isTTY && stdout.isTTY);
  async function run(line: string) {
    const loading = terminal && line.endsWith("--advise") && suggest;
    if (loading) stdout.write("Checking synthetic evidence…");
    const result = await execute(line, suggest);
    if (loading) stdout.write("\r\x1b[2K");
    stdout.write(result + "\n");
  }
  if (process.argv.length > 2) return run(process.argv.slice(2).join(" "));
  const rl = createInterface({input: stdin, output: stdout, terminal, historySize: 0});
  rl.setPrompt(process.env.NO_COLOR !== undefined ? "hydro > " : "\x1b[36mhydro › \x1b[0m");
  if (terminal) {
    stdout.write(help + "\n\n");
    await run("/queue");
    rl.prompt();
  }
  try {
    for await (const line of rl) {
      if (line.trim() === "/quit") break;
      if (line.trim()) await run(line);
      if (terminal) rl.prompt();
    }
  } finally {
    rl.close();
  }
}

void main().catch(() => {
  process.stderr.write("HydroShield could not read or validate a local demo fixture.\n");
  process.exitCode = 1;
});

