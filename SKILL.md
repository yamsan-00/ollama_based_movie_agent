---
name: ollama-movie-agent
description: Working guide for the Movie Chatbot System — a Python app combining TMDB API data, MySQL storage, and an Ollama (LLaMA 3) chatbot with a CLI and a Streamlit web UI. Use when developing, debugging, running, or extending this repo.
---

# Ollama-based Movie Agent

Movie information and recommendation system: searches movies (local MySQL DB + live TMDB API in parallel), generates LLM-based recommendations and chat responses via Ollama, and keeps data fresh with a background scraper.

## Commands

```bash
pip install -r requirements.txt   # install deps (Python 3.8+)

python main.py                    # CLI: menu with search (1) and exit (2)
streamlit run app.py              # web UI on http://localhost:8501

docker compose up --build         # app (port 8501) + MySQL 8 (port 3306)
```

Required services: MySQL 8 with a `media_db` database (`utf8mb4`), and Ollama running (`ollama serve`, `ollama pull llama3`). Configuration comes from `.env` (see `.env.example`):

| Variable | Purpose |
|---|---|
| `TMDB_API_KEY` | TMDB **v4 read access token**, sent as `Authorization: Bearer`. Required — scraper raises without it. |
| `OLLAMA_MODEL` / `OLLAMA_BASE_URL` | LLM choice (default `llama3` at `http://localhost:11434`) |
| `MYSQL_HOST/DATABASE/USER/PASSWORD/PORT` | DB connection (default `localhost` / `media_db` / `root`) |

## Architecture

Each module owns one layer; imports are flat (same directory):

- `main.py` — CLI entry point. Creates `MovieSystem`, starts background scraper, runs the menu loop.
- `app.py` — Streamlit UI. Wraps `MovieSystem` in `@st.cache_resource` (one shared instance).
- `system.py` — `MovieSystem` orchestrator. Wires scraper + database + chatbot, runs DB and TMDB searches in parallel via `ThreadPoolExecutor`, merges/dedupes results, schedules background scraping (12h interval) with `schedule` + a background thread.
- `scraper.py` — `MovieScraper`: TMDB REST client. Bearer auth, in-memory URL cache with `CACHE_EXPIRY_SECONDS` expiry, random 1–3s delay between requests (TMDB limit: ~40 req/10s), 3 retries with backoff.
- `bot.py` — `MovieChatbot`: LangChain `ChatOllama`. `analyze_intent()` classifies queries as `movie_search` / `knowledge_query` / `database_query`, then `generate_response()` or `generate_recommendations()` (recommendations are grounded in the top-3 similar movies from the DB). Fragile string parsing of LLM output — falls back to `knowledge_query` on any error.
- `database.py` — `MovieDatabase`: mysql-connector with context-managed connections, `ensure_database()` creates schema on startup. Tables: `movies`, `streaming_platforms`, `similar_movies`, `movie_recommendations`, `scraping_history`. Has its own query cache and imports `MovieScraper` for on-demand enrichment.
- `configs.py` — env-driven constants (`VERBOSE_LOGGING`, `MAX_INPUT_ATTEMPTS`, `CACHE_EXPIRY_SECONDS`). Note: `README.md` calls it `config.py` — wrong; the file is `configs.py`.
- `utils.py` — `timeit` decorator (logs only when `VERBOSE_LOGGING=True` and >0.5s), custom exception hierarchy (`MovieSystemError` → `APIError`/`DatabaseError`/`ScrapingError`/`LLMError`), shared `logger`.

## Gotchas

- **Log path is `../movie_system.log`** — every module writes one directory *above* the project root. Run the app from inside the repo, and look for the log in the parent folder.
- `bot.py` parses intent by substring-matching the LLM's JSON-ish output; it never uses real JSON parsing. If you change the intent prompt, keep the exact keys (`intent`, `movie_title`) or fix `_parse_llm_response` too.
- The scraper caches raw `requests.Response` objects keyed by URL — long-running processes grow this dict unboundedly.
- `MovieSystem` holds a long-lived `ThreadPoolExecutor` (4 workers) for the background scraper, but `search_movie_flow` creates a *second* executor per search — don't assume searches reuse it.
- `README.md` is partly stale: it references `chatbot.py`/`config.py` (actually `bot.py`/`configs.py`), an OpenAI option (code only supports Ollama via `langchain-ollama`), and a 5-table schema described in `database.py`.
- Search results merge DB rows (Python `date` objects) and TMDB JSON (string dates) — handle both shapes, like `search_movie_flow` in `system.py` does.

## Conventions

- PEP 8, docstrings on new functions, flat single-file modules (no package hierarchy).
- Errors are caught, logged, and degraded gracefully — methods return fallback strings/dicts instead of raising, so the UI never crashes.
- New env variables go in `.env.example` and the table above.
