# Deploying MyChatGPT to a permanent cloud host

Simple version: this project is **one server**. FastAPI serves your React
frontend *and* the `/api/...` backend from the same address, so in
production there is no cross-origin (CORS) problem and the frontend
(no `localhost` addresses in it — it calls `/api/...` on its own origin)
works unchanged.

```
Phone / laptop browser
        |
        v
https://YOUR-APP.up.railway.app        <- public URL
   |-- /            React frontend (built into the Docker image)
   |-- /api/...     FastAPI backend
   |-- /health      health check
        |
        +--> Cloud MySQL database   (users, conversations, messages)
        +--> Cloudflare Workers AI  (chat answers + image understanding)
```

## What runs where (honest notes)

- **Chat AI providers.** `backend/app/services/llm_service.py` supports
  Ollama (local), Cloudflare Workers AI, Google Gemini and OpenAI; the UI
  only lists providers whose backend env vars are set. Default order:
  per-request choice → per-user setting → `AI_PROVIDER` env →
  Cloudflare (if configured) → Ollama. Your laptop Ollama (port 11434) is
  *not* reachable from the cloud — in the cloud set `AI_PROVIDER` to a
  provider you have keys for (Cloudflare works as before), or host Ollama
  on a reachable URL and set `OLLAMA_BASE_URL`.
- **MCP is wired into chat.** FastAPI starts one shared MCP client at
  startup (stdio, inside the same container/process — the MCP server is
  never exposed on the network, authenticated or otherwise), discovers
  tools once (`add_numbers`, `get_greeting`, `search_web`) and serializes
  calls, so users never share tool-call state. `mcp==1.30.0` is in
  `requirements.deploy.txt`. If MCP fails to start, chat still works and
  reports tools as unavailable. Set `MCP_ENABLED=false` to disable.
- **Web search is free DuckDuckGo** (no API key): the MCP `search_web`
  tool queries DuckDuckGo lite/html and returns titles/URLs/snippets,
  which are shown as source links under answers. DuckDuckGo may
  rate-limit/block bursts; failures are reported honestly to the user
  ("search unavailable") — results are never fabricated. Search results
  are treated as untrusted data by the AI and result pages are never
  fetched by the server.
- **Database:** locally it is MySQL on `localhost`. On a cloud host
  `localhost` would mean "inside the container", so the cloud database's
  address is given through environment variables (below).
- **Empty cloud database:** the server now creates the tables by itself at
  startup (`Base.metadata.create_all`), so a fresh database works.
  Your existing users/chats from the laptop database are *not* copied
  automatically — import `backup.sql` if you want them (step 6).

## Recommended host: Railway (app + MySQL together)

Why: one account, one dashboard, deploys this project's existing
`Dockerfile`, can add a MySQL service next to the app, and gives a public
`*.up.railway.app` URL with HTTPS included.

### Costs (checked on railway.com/pricing)

- **Free Trial:** $0, **$5 of usage credit for 30 days, no credit card**.
- **Free plan:** $0/month with $5/month of usage credits, but services
  **sleep after 5–10 minutes** idle (first visit after idle wakes them,
  can take ~30–60s).
- **Hobby:** **$5/month**, includes $5/month of usage, always-on.
  Usage above the included credit is billed per second
  (memory ≈ $10/GB-month, CPU ≈ $20/vCPU-month). A small app + small
  MySQL typically lands around the included credit; watch the estimate
  in the dashboard before upgrading anything.

No paid change is made until you enter payment details yourself.

### Steps (you do the login steps; I guide)

1. Create / log in to Railway in your browser (no card needed for the
   trial): https://railway.com
2. **New Project** → **Deploy from GitHub repo** → choose
   `shravanipurohit5-ai/MyChatGPT`, **or** use the Railway CLI
   (`railway login` in a browser, then `railway up` from `E:\MyChatGPT`).
   Railway detects the `Dockerfile` automatically.
3. In the same project, **Add service → Database → MySQL**.
4. On the **app service → Variables**, add (values from the MySQL service
   and your existing `.env` — paste them into Railway yourself, never
   into chat/code/Git):
   - `DATABASE_URL` — Railway MySQL reference variable, or the
     `DB_HOST` / `DB_PORT` / `DB_USER` / `DB_PASSWORD` / `DB_NAME` set
     (either works; see `.env.example`).
   - `SECRET_KEY` — same idea as your local one; use a new long random
     string for the cloud. **Note:** changing it invalidates old login
     tokens (existing users just log in again) — it does not change
     passwords.
   - `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` — same values as
     your local `.env`, entered only in Railway's variables screen.
   - `AI_PROVIDER=cloudflare` (or `gemini`/`openai` with their keys) —
     local Ollama does not exist in the cloud container.
   - Optional: `GEMINI_API_KEY` / `OPENAI_API_KEY` to enable those
     providers in the model selector; `COOKIE_SECURE=true`
     (`APP_ENV=production` also works) for the login cookie over HTTPS.
   - Do **not** set `PORT` yourself — Railway provides it and the
     Dockerfile already starts Uvicorn on `$PORT`.
5. On the app service, **Networking → Generate Domain** to get the
   public `https://....up.railway.app` URL.
6. Optional — bring your laptop data: import `backup.sql` into the cloud
   MySQL (e.g. from the Railway MySQL service's data/query tab, or with
   a MySQL client using the cloud credentials). Until then the cloud
   app starts with empty tables and you can register a fresh account.
7. Verify (from your phone, Wi-Fi off):
   - Open the URL → login screen appears.
   - Register a new account → log in → send a chat → reply arrives.
   - Upload a small JPG/PNG → image answer arrives.
   - Close/reopen → chat history is still there.

### Redeploying after code changes

Push to GitHub (or run `railway up` again). Railway rebuilds the Docker
image, which rebuilds the frontend (`npm run build`) and installs only
`requirements.deploy.txt` — the slim production dependency list. Your
full local `requirements.txt` is untouched.

## Alternatives considered

| Host | Why not first choice |
| --- | --- |
| Render | Free web service (512 MB, sleeps) works with this Dockerfile, but Render has **no MySQL** (PostgreSQL only), so you would also need an external MySQL such as TiDB Cloud Starter (free allowance: 5 GiB row storage / 50M request units per instance). Paid starter ≈ $7/month. |
| Google Cloud Run | Your laptop already has a GCP project (`mychatgpt-analytics-mcp`) and `gcloud`, but **no billing account is attached** — Cloud Run needs one, and Cloud SQL MySQL is paid. Viable later with TiDB as the database. |
| Cloudflare Tunnel (quick) | Free public URL in minutes with no account, but it only works while this laptop/server is on and the URL changes on restart. Good for a quick demo, not permanent. |

## Existing local database

`python -m backend.app.database.migrate` applies additive-only changes
(new `user_settings`/`uploaded_files` tables, provider/sources columns
on `messages`, owner indexes) and converts `conversations.user_id` to
NOT NULL only after verifying zero owner-less rows. It never deletes
data and is safe to re-run. Fresh databases get the full schema from
`Base.metadata.create_all` at startup as before.

## Security checklist

- `.env` is git-ignored and Docker-ignored; real secrets go only into
  the host's variable screens.
- `backup.sql` (contains account password hashes) is now git/Docker
  ignored too — do not upload it to GitHub or paste it anywhere public.
- `CORS_ORIGINS` is only needed if you later host the frontend on a
  different domain than the API. Same-origin deployment needs none.
- Login also sets an HttpOnly cookie (`COOKIE_SECURE=true` behind
  HTTPS); Bearer tokens still work for API clients. The frontend's
  saved-accounts switcher (existing feature) keeps tokens in
  localStorage, so keep the deployed site free of injected scripts.
- Rate limits (login/register/chat) are in-process counters: correct
  for one server process, per-worker if you ever scale out.
- Uploaded images are stored on the server disk under `UPLOAD_DIR`
  (default `./uploads`, per-user subfolders) — point it at a persistent
  volume in production or re-uploads/attachments will vanish on redeploy.
- MCP is **not** exposed on any port: it runs as an internal stdio
  subprocess. Only authenticated FastAPI `/api/...` routes are public.
- Stateless JWT logout clears the cookie and the client's copy; a
  copied token remains valid until expiry (24h) unless you rotate
  `SECRET_KEY`.
