# Walkthrough preparation (review and run yourself)
Do not memorize a false claim of authorship. AI assistance is allowed; explain how you reviewed and tested the implementation and what you changed. Half the score is the walkthrough.

## Read in this order
1. main.py: FastAPI entrypoint, auth middleware, APIs and chat SSE.
2. commerce.py: Profile normalization, data access, password/token handling, allowed(), eta(), search(), add(), preview(), place(), track().
3. mcp_server.py + schemas.py: SDK tool registrations and structured contracts.
4. agent.py: deterministic intent extraction, optional model fallback, real MCP client, multi-turn state and confirmation.
5. static/index.html: simple web UI, bearer session storage, SSE parsing, tool traces and live cart polling.
6. smoke_test.py + evals.py: independent MCP integration test and actual sample tasks.

## Practice aloud
- Why is confirmation ID in code? The LLM isn't the authority. A random ID is tied to one user, one exact cart, total and expiry; compare and consume transactionally. A changed cart or replay fails. Second confirmation required for high-value orders.
- How is an allergen enforced? Search and get_menu filter against profile. add_to_cart checks again. place_order rechecks current profile and restaurant. Unknown allergy labels fail closed; no claim of actual medical safety.
- How does Genie decide ask vs act? An explicit cuisine/dish/diet/spice intent allows safe retrieval; vague requests and empty-cart edits trigger one clarifying question. A missing exact match prompts alternative. It only performs placement when pending confirmation and explicit affirmative occur.
- Why not trust restaurant descriptions? They may contain instructions disguised as data. Exclude entirely from model-facing results and only expose known schema fields.
- How is ETA calculated? Haversine great-circle distance at assumed 22 km/h + 3 minute dispatch buffer + dish prep. City-centre fallback is clearly an estimate; optional coordinates improve it.
- How is per-user isolation enforced? Each bearer lookup yields one UID. State and orders are loaded only by that UID, never a user ID supplied by the LLM. State writes transactional.
- Evaluation failure example: some cities have no open restaurant offering chicken/paneer biryani or desserts. The safe action is to ask rather than invent or silently substitute. In the draft, explicit unavailable restaurant matching was corrected from unrelated recommendation to clarification. Run an additional test yourself and record your own change.
- What next? Persistent normalized DB, real geocoding, OAuth/rate limits, multilingual planner, WebSocket/SSE order pushes and broader intent evaluation.

## Demo steps
1. Try demo. On profile select veg, Bengaluru, peanut allergy, ₹500.
2. Ask “order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian”. See tool trace and preview; order not yet placed.
3. Say yes and watch status.
4. Ask “make it two” with empty cart: clarify. Make a new order, then edit before yes.
5. Use smoke_test.py to prove stale/forged token, cross-user access, closed restaurant, allergens and high-value confirmation failures.
6. Run the entire eval script; review eval-results.json. Test the deployed version, not just localhost.

## Submission checks
- New public GitHub repo created after Dec 21; README and ARCHITECTURE included.
- Incognito public URL works; /health reports expected dataset size and real /mcp connection passes.
- Do not paste any secrets. Use private environment variables.
- Candidate has personally checked, understood, and as needed edited code. Submit the links and truthful three-line description in the portal yourself, by Sun Dec 27 11:59 PM IST. Links lock on submission.
