# Run Hydro on your own model server

Hydro can use a private model instead of a paid AI service. The agent team, its sources and its checks stay the same. Only the model changes. The case review uses the same model.

The idea comes from Akamai's sample [akamai-functions-llm-chatbot](https://github.com/akamai-developers/akamai-functions-llm-chatbot). The sample has no license file, so HydroShield copies none of its code.

## On your own computer

Install [Ollama](https://ollama.com) and get a model. Then add these lines to `.env` and start the demo as usual.

```sh
HYDROSHIELD_LLM_URL=http://127.0.0.1:11434/v1
HYDROSHIELD_LLM_MODEL=qwen2.5:14b
```

`HYDROSHIELD_LLM_FAST_MODEL` can name a smaller model for the planner and the specialists. On a computer with little memory, leave it empty, because two models don't fit.

In a try on 22 December 2026 with `qwen3.5:4b` on an Apple M3 with 8 GB, Hydro answered four of five questions with the right sources, in 35 to 59 seconds each. For the fifth, in Portuguese, the model gave no answer, so Hydro now shows the scenario itself. In two case reviews, the model chose the step for INTAKE-01 in 82 seconds. For INTAKE-02 it was too slow, so the fixed rules chose the step and the hold stayed. This is a small check, not an evaluation.

## On a GPU server, later

Hosting on Akamai is future work. Nothing is set up there now.

Any server with the same API works, on Akamai Cloud or elsewhere. HydroShield accepts it only with both of these:

- an https address
- `HYDROSHIELD_LLM_TOKEN` with at least 24 characters, which the server checks on every request.

Ollama checks no token itself. Put a web server such as Caddy or nginx in front of it for https and the token, and close port 11434 to the internet. The sample's own setup leaves that port open to everyone over plain http, so anyone who finds the address can use the paid GPU.

On a public site, the owner's model also needs `HYDROSHIELD_ALLOW_SERVER_KEY` and `HYDROSHIELD_ACCESS_TOKEN`, like a paid key. Visitors without the access token get answers without AI.

## What Hydro takes from the sample

| In the sample | In Hydro |
| --- | --- |
| One private model behind the chat | The same, through the settings above |
| Blocks questions that try to change its instructions | The same idea, in English, Portuguese and Thai. Hydro then answers without AI, and doesn't log the question |
| Blocks "by the way" and "could you also" | Left out. Hydro's planner splits questions with several parts |
| At most 500 characters | Already 300 |
| Keeps the chat on the server | Left out. Hydro never saves questions. The last turns stay in the browser tab |
| Keeps every answer until someone clears it | Left out. An old answer could show an old reading. Hydro reuses an identical request for 10 minutes |
| All facts are in the prompt, with no document search | Hydro's research team finds the sources for each question |
| Runs on Akamai Functions | Future work. That platform runs WebAssembly, and Hydro's team is a Python service |
