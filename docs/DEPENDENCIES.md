# Dependencies

HydroShield installs in small groups. Each group holds only what its own code imports, and `uv.lock` pins every version. PyTorch is only in `train`, so the website, the agents and the camera service never load it.

```sh
uv sync --locked --extra demo   # the dashboard, agents and camera service
uv sync --locked --extra full   # everything, with training and tests
```

## Groups

"Packages" counts what gets installed on a Mac, with everything the group needs.

| Group | For | Declared | Packages |
| --- | --- | --- | --- |
| Base | Every part | 3 | 7 |
| `core` | Dashboard and its API | 4 | 25 |
| `agents` | Review agents | 7 | 52 |
| `rag` | Search for Hydro | 1 | 38 |
| `satellite-infer` | Run the exported satellite model | 1 | 11 |
| `camera` | Camera model service. Includes `satellite-infer` | 2 | 13 |
| `train` | Train and export models. Includes `camera` and `geo` | 8 | 63 |
| `analysis` | Tables, figures, studies | 5 | 26 |
| `geo` | Satellite files | 2 | 17 |
| `mcp` | Tools for other AI apps | 1 | 31 |
| `postgres`, `redis` | Optional record stores | 1 each | 9, 8 |
| `earth` | Earth Engine, off by default | 1 | 33 |
| `research` | `openai`, used by the public indicators review and the OpenRouter smoke test. Not shipped on the site. Part of `full` | 1 | 2 |
| `tensorflow` | Linux only, for one old experiment | 1 | None on a Mac |
| `dev` | Tests | 2 | 12 |

The public site does not use these groups. It has its own short list in `deploy/vercel/pyproject.toml`, and the two Docker images have locked lists in `backend/`.

## Which part may use what

| Part | Folder | Heavy packages | Must not import |
| --- | --- | --- | --- |
| Dashboard and API | `backend/*.py` | None at start | NumPy, PyTorch, pandas, LangChain |
| Review agents | `backend/agents/` | LangChain and LangGraph at start. ONNX Runtime and Qdrant when first used | PyTorch, pandas, OpenCV |
| Camera service | `backend/app/` | OpenCV at start. ONNX Runtime and Qdrant when first used | PyTorch, Transformers, pandas |
| Shared rules and records | `src/hydroshield/sessions.py`, `roles.py`, `events.py`, `accounts.py` | None | Any of the above |
| Satellite indices and scores | `src/hydroshield/evaluation/` | NumPy, Rasterio, SciPy | Dashboard code |
| Training | `src/hydroshield/cli/train_*.py`, `finetune_sen1.py`, `pipelines/` | PyTorch, Transformers | Dashboard code |
| Second engine | `backend/agents/adk_engine.py` | Google ADK 2.15.1, the `adk` group | Loads only when somebody picks it. LangGraph runs never load it |
| Framework comparison | `backend/evals/` | Nothing more | Nothing here reaches the site |
| MCP server | `backend/agents_mcp.py` | `mcp` | PyTorch, pandas |

`tests/test_module_boundaries.py` starts the dashboard, the agents and the camera service, then fails if one of them loaded a package that it must not.

The agents need LangGraph for every review, so it loads with them. That is most of their start time.

## Size and start time

Measured on 17 December 2026 on an idle Mac, from the built public bundle. Each time is the middle of seven starts.

| | Before | After |
| --- | --- | --- |
| Public bundle | 22.3 MB, 329 Python files | 20.5 MB, 127 Python files |
| Dashboard start | 273 ms, 760 modules | 248 ms, 670 modules |
| Agents start | 547 ms, 1,611 modules | 530 ms, 1,558 modules |

`scripts/bundle_files.py` follows the imports of the two public functions, so training code stays out of the bundle. The satellite model is 15 MB of what is left.

## Common machine learning libraries

| Library | Status here |
| --- | --- |
| NumPy | Used by the indices, models and studies |
| pandas | Used by studies and data checks only |
| Matplotlib | Used by figures only |
| Seaborn | One notebook. Not in any group |
| Plotly | Not used, not installed |
| scikit-learn | Used by studies and the first satellite comparison |
| XGBoost | One archived notebook. Not installed |
| LightGBM, CatBoost | Not used, not installed |
| PyCaret, Auto-sklearn, H2O, TPOT, FLAML | Not used, not installed |
| Optuna | Was listed but never imported. Removed from the list |
| TensorFlow | One old training script, Linux only. Not installed |
| Keras | Not used, not installed |
| PyTorch | Used for training only |
| PyTorch Lightning, fastai | Not used, not installed |
| NLTK, spaCy, Gensim | Not used, not installed. Hydro searches with Qdrant |
| Hugging Face Transformers | Used for training SegFormer and some studies |

A new library needs a reason: name the code that will import it, its size and its group.
