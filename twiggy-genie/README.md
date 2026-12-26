# Twiggy Genie
A simulated food-commerce assistant with a remote, authenticated MCP server and a browser chat that uses the very same MCP tools. Built against the supplied India AI Open dataset: 120 restaurants, 3,000 dishes, six cities, 40 evaluation requests.

## Quick start (Windows PowerShell)
Requirements: Python 3.12+, Git. No API key needed for the deterministic mode.
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```
Open http://127.0.0.1:8000 and click **Try demo** for a fresh user. Or sign up with an email and a password you choose, then customize the profile. No real payment or delivery occurs. The API documentation is at /docs and /health checks the catalogue.

Optional: copy .env.example to .env; set DATABASE_URL to a PostgreSQL connection string for durable state. SQLite is used otherwise. Set LLM_API_KEY, LLM_BASE_URL and LLM_MODEL to an OpenAI-compatible provider you are authorized to use. The optional model interprets unfamiliar food requests; deterministic code controls all filters, cart actions and confirmation. Configure provider token rates in the two cost environment variables if measuring model calls. Never commit .env.

## MCP endpoint /mcp
Example test identity (creates a fresh user on every request):
```bash
curl -X POST http://127.0.0.1:8000/api/eval/token -H "Content-Type: application/json" -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```
On Windows PowerShell:
```powershell
$token = (Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType 'application/json' -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}').token
```
Use the returned token as Authorization: Bearer TOKEN. The endpoint is Streamable HTTP, stateless, JSON responses. For an external client use its custom remote Streamable HTTP server configuration; e.g. Cursor:
```json
{
  "mcpServers": {
    "twiggy": {
      "url": "https://YOUR-DEPLOYMENT/mcp",
      "headers": {"Authorization": "Bearer YOUR_TEST_TOKEN"}
    }
  }
}
```
Use your personal token locally; don't commit this configuration. MCP Inspector (npx @modelcontextprotocol/inspector) can connect using Streamable HTTP, the endpoint and Bearer header. The official Python SDK client used in smoke_test.py is another tested real client. No OAuth discovery support; direct bearer authentication is the competition contract.

| Tool | Purpose |
|---|---|
| search_restaurants | query, cuisine, diet, veg, max_price, min_rating, max_eta, spice range, allergen exclusions, limit |
| get_menu | authenticated city's eligible dishes by restaurant_id |
| add_to_cart | dish_id, quantity, add/set/remove/replace/clear, optional explicit cap |
| view_cart | item quantities, INR total, ETA and budget warning |
| preview_order | returns exact cart, expiry and confirmation_id |
| place_order | valid confirmation_id required; confirm_high_value only after additional consent |
| track_order | order_id or last order; ownership enforced |
| cancel_order | allowed before dispatch; owner only |

Sample flow: search → menu → add → preview → ask user explicitly → place → track. A cart change invalidates previous confirmation; single-use ID expires after five minutes.

## Evaluations
In a second terminal, while the server is running:
```powershell
.\.venv\Scripts\python.exe smoke_test.py
.\.venv\Scripts\python.exe evals.py --url http://127.0.0.1:8000
```
The first uses a real official MCP SDK client for eight typed schemas, auth, cross-user isolation, diet/allergens, closed restaurants, filters, prompt-injection exclusion, invalid/stale/replayed IDs and high-value confirmation. The second sends all 40 provided intents through the actual HTTP chat endpoint, checks cart constraints and order state, confirms preview in separate turns and reports per-case metrics. No model key was used in the measured deterministic baseline.

**Measured local results:** 36/40 task success (90%), 0 observed constraint violations, 3.2 mean MCP tool calls per task, 157.15 ms mean end-to-end latency, USD 0.00 model cost (deterministic mode).
See eval-results.json for the raw results. No hidden test results are claimed. Safe refusal is necessary when the requested dish doesn't exist in that city; the strict evaluator records those tasks as failures rather than pretending the order was completed. Case 6 names “Spice House 7”, absent from the supplied catalogue, so Genie now explicitly asks for a different restaurant rather than silently choosing an unrelated one. This is preferable to fabricating an availability.

## Feature status
- M1: accounts, PBKDF2 password hashing, random hashed bearer tokens, profile (address/diet/allergens/budget), per-user isolation. Optional lat/lng via profile API.
- M2: seeded search/menu/cart/orders API; ETA via Haversine distance + prep + 3 minutes; closed restaurant checks; orders advance from PLACED to DELIVERED on elapsed time.
- M3: eight MCP tools with typed input/output; local integration tested. Public deployment requires owner credentials.
- M4: conversational intent planner and optional LLM fallback; ask, edit, preview, wait for confirmation. Deterministic confirmation, not model-generated.
- M5: profile diet/allergy and open/city validation on reads, mutation and placement; explicit requested budget enforced; separate high-value/budget confirmation; descriptions excluded from model-facing results.
- M6: end-to-end 40-intent evaluation and honest results.
- G1: SSE tool-call trace and result; not token-by-token prose.
- G2: basic usual-order suggestions from last order. G3: live cart and status panel polling every 4 seconds (not push into chat).
- Not implemented: real payments; voice, group shares, weather; full geocoding; external OAuth; distributed rate limiting. One restaurant per cart. Real-world allergen cross-contact is not inferred from catalogue tags.

## Deploy to Render (owner must complete)
Create a new **public** GitHub repository, for example twiggy-genie. Do not use a pre-existing repository. Review the code and demo; commit the source after the challenge started. From the extracted folder:
```powershell
git init
git add .
git commit -m "Build Twiggy Genie MCP commerce assistant"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/twiggy-genie.git
git push -u origin main
```
GitHub credential-manager sign-in may be required. Never enter credentials in chat.
Create a PostgreSQL database using an existing account (e.g. Neon) and copy its connection string to a private Render environment variable, DATABASE_URL. Render's free web service has an ephemeral filesystem, so do not rely on a local SQLite file for durable deployment. The app supports both PostgreSQL and SQLite. PostgreSQL path should be retested with your actual database before submitting.
In https://dashboard.render.com/ choose New → Web Service → connect the new GitHub repo; select Python and free plan if available:
- Build: pip install -r requirements.txt
- Start: uvicorn main:app --host 0.0.0.0 --port $PORT
- Health check: /health
- Environment: DATABASE_URL; optional LLM_* configuration.
Free instances can sleep; test incognito and keep the service available through 31 January. Check free-tier limits/expiry and do not use an external keep-awake service against any provider rules. An always-on paid instance is optional, not necessary for local testing.
After deploy, test the public home, /health, /mcp with your test token and smoke_test.py with TEST_URL set to public URL, and re-run evals.py with --url set to public URL. Only submit after these work.

## AI usage log
ChatGPT/Flash generated the initial architecture, Python code, web UI, tests, documentation and debugging suggestions on December 25, 2026 from the user-provided competition brief. The local evaluation and MCP integration tests were actually executed. The report makes no claim that the candidate authored all code independently. The candidate must review, modify as appropriate, understand the implementation and personally complete the walkthrough and submission declaration. Add your own changes and testing here before submitting.

See ARCHITECTURE.md and WALKTHROUGH.md for design and review notes.
