# HydroShield review terminal

Use this terminal to walk through the synthetic review queue offline and compare the scores of the research models. The terminal works with the public checkout. It needs Node.js 20.6+ and npm.

```sh
cd frontend/terminal
npm ci --ignore-scripts
npm start
```

| Command | What to look for |
| --- | --- |
| `/queue` | Both locked outcomes and the reason for each one. |
| `/review 1` | Check the two scheduled readings. Identify who can review a referral. |
| `/review 2` | Find the missing sensor value. The bench result cannot fill the gap. |
| `/scores` | Compare optical methods on a US event and inspect a separate camera study. |
| `/help` or `/quit` | Show the commands or exit. |

For a single result use `npm start -- /review INTAKE-02`. The terminal calls the [same demo worker](../site/worker.js) in memory. It opens no port, loads no dotenv file and writes no transcript. The [tools](src/tools/index.ts) validate fixed cases and bundled research results. The terminal has no file, policy search or operational controls.

## Optional evidence advice

Only `/review 1 --advise` and `/review 2 --advise` (or the matching case IDs) opt into the [OpenRouter agent SDK](https://github.com/OpenRouterTeam/skills/tree/main/skills/create-agent-tui). Supply `OPENROUTER_API_KEY` and `HYDROSHIELD_TUI_MODEL` (a provider/model ID) through the terminal process environment. Never include keys in commands or browser code. Provider charges and data policies can apply.

The [advisor](src/agent.ts) sends a fixed synthetic case ID, synthetic flag, readings, lab result, status and allowed evidence titles. It cannot receive user prose, local records or retrieved policies. A matching key selects local wording. Missing settings, a timeout, errors or invalid output keep the local focus. The status and next reviewer always come from the case. The hosted demo has separate server-side Decisions settings.

Run `npm run check` and `npm test` here for offline verification. See the [architecture](../../docs/ARCHITECTURE.md), [satellite evaluation](../../docs/SATELLITE_EVALUATION.md) and [camera report](../../docs/BASELINE.md) for limits and denominators.

