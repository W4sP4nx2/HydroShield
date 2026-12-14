export interface AdviceConfig {
  key: string;
  model: string;
}

// No dotenv autoload, credential files, history or user-defined model URLs.
export function adviceConfig(env: NodeJS.ProcessEnv): AdviceConfig | undefined {
  const key = env.OPENROUTER_API_KEY?.trim();
  const model = env.HYDROSHIELD_TUI_MODEL?.trim();
  if (!key || !model || !/^[\w.-]+\/[\w.:-]+$/.test(model)) return undefined;
  return { key, model };
}

