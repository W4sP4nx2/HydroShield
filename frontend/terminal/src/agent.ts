import type { AdviceConfig } from "./config.js";
import type { Case, Focus } from "./tools/index.js";

export interface Packet {
  synthetic: true;
  id: Case["id"];
  readings: Case["readings"];
  status: string;
  lab: string;
  choices: Record<string, string>;
}
export type Suggest = (packet: Packet) => Promise<string>;

// The only external operation is an explicit, bounded review of a fixed fixture.
// The model has no local tools. Its text is never displayed.
export function openRouter(config: AdviceConfig): Suggest {
  return async (packet) => {
    const { OpenRouter, stepCountIs } = await import("@openrouter/agent");
    const router = new OpenRouter({apiKey: config.key});
    const result = router.callModel({
      model: config.model,
      instructions: "Select the evidence most useful to verify the fixed synthetic status. Return only one key from choices. Never propose an action or change the status.",
      input: JSON.stringify(packet),
      maxOutputTokens: 32,
      stopWhen: stepCountIs(1),
      signal: AbortSignal.timeout(9000),
      store: false,
    });
    return await result.getText();
  };
}

export async function focusFor(
  item: {record: Case; fallback: Focus; options: Record<string, Focus>},
  advise: boolean,
  suggest?: Suggest,
) {
  const {record, fallback, options} = item;
  const local = (mode: string) => ({mode, ...fallback});
  if (!advise) return local("Local replay");
  if (!suggest) return local("Local replay · key or model missing");
  try {
    const answer = (await suggest({
      synthetic: true, id: record.id, readings: record.readings,
      status: record.state, lab: record.lab,
      choices: Object.fromEntries(Object.entries(options).map(([id, value]) => [id, value.title])),
    })).trim();
    if (Object.hasOwn(options, answer)) return {mode: "OpenRouter · optional focus", ...options[answer]};
    return local("Local replay · choice rejected");
  } catch {
    return local("Local replay · provider unavailable");
  }
}

