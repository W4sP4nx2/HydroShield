import { focusFor, type Suggest } from "./agent.js";
import { queue, review, scores } from "./tools/index.js";
import { queueView, reviewView, scoreView } from "./renderer.js";

export const help = [
  "HydroShield   /   synthetic intake review",
  "  /queue                 Show both rule outcomes",
  "  /review 1              Check high readings (or INTAKE-01)",
  "  /review 2              Check the missing sample (or INTAKE-02)",
  "  /review 1 --advise     Send only this synthetic case for optional OpenRouter focus",
  "  /scores                Inspect separate satellite and camera results",
  "  /help                  Show commands",
  "  /quit                  Exit without saving a transcript",
].join("\n");

export async function execute(command: string, suggest?: Suggest) {
  const input = command.trim();
  if (input === "/queue") return queueView(await queue());
  if (input === "/scores") return scoreView(await scores());
  if (input === "/help") return help;
  const match = /^\/review\s+(?:INTAKE-0)?([12])(?:\s+(--advise))?$/.exec(input);
  if (!match) return "Use /help. Only the two fixed demo cases are accepted.";
  const item = await review(match[1] === "1" ? "INTAKE-01" : "INTAKE-02");
  const selected = await focusFor(item, Boolean(match[2]), suggest);
  return reviewView(item.record, selected);
}

