# Architecture
```text
                    External AI client / MCP Inspector
                                  |
                     HTTPS Streamable HTTP + bearer
                                  |
Browser (chat + cart) -> FastAPI /api/chat -> Genie planner
       |                              |          |
       | REST /api/profile, /cart     |     MCP SDK client (loopback)
       |                              |          |
       +------------------------------+------ /mcp (8 MCP tools)
                                             |
                                     Commerce domain services
                                      /                 \
                    supplied JSON catalogue              user DB
                     120 restaurants, 3000 dishes     SQLite OR PostgreSQL
```
## Data model
Catalogue: restaurant(id, name, city, cuisine, lat/lng, is_open, rating); dish(id, restaurant_id, price, veg_type, jain_friendly, allergens, prep_minutes, spice_level, rating). Original IDs preserved. Catalogue is immutable for this challenge. Restaurant descriptions are deliberately withheld from tool responses.
Users: id primary key, email unique, password PBKDF2 hash with random salt, token SHA256 hash unique, JSON state. State contains profile, cart {dish_id: quantity}, orders {order_id: immutable checkout snapshot + current simulated status}, confirmation, chat pending context, last plan. A separate JSON state per user is simple for the demo; each write locks the user's row in PostgreSQL or uses BEGIN IMMEDIATE in SQLite. Transactions roll back on rejection. A production system should normalize carts, orders, order lines and inventory; add indices and proper migrations.
## Safety and decision flow
1. Validate authenticated identity on every REST and MCP operation.
2. Retrieve only restaurants in profile city and open, only diet/allergen-safe dishes. Unknown allergens fail closed rather than guessing.
3. Search ranks by rating, ETA, price. ETA is prep + Haversine travel at 22 km/h + 3 minutes; address coordinates can be set explicitly, otherwise a city-centre estimate is used.
4. Cart edits enforce the same constraints; explicit user budget passed as max_total and validated in code. Default budget is advisory but requires explicit override confirmation. New cart edit invalidates token.
5. Preview snapshots cart and exact total, generates 192-bit random one-use confirmation ID valid 300 seconds. UI presents total and ETA. Agent processes a literal affirmative separately; above ₹2,000 or default budget a second affirmative is required. Server separately validates high-value confirmation flag, cart snapshot, current diet and open status before mutation.
6. On placement, transaction adds an immutable order and clears cart plus confirmation. Status is derived from timestamps (10/25/55/90 seconds), with owner-scoped cancellation until dispatch.
7. Prompt injection: restaurant descriptions are stripped; the optional LLM only handles user-text planning, cannot execute writes. Strings are rendered using textContent, not innerHTML.
## Tradeoffs
- Local deterministic parser offers reliable zero-cost fallback and auditability but limited conversational breadth. Optional LLM extracts query/cuisine/quantity for unfamiliar requests, with safety fields generated separately. No LLM secrets used in baseline tests.
- HTTPS deployment with static bearer token supports competition requirements, not production OAuth. Stateless transport supports separate requests and no server notification stream. Web chat sends SSE events per tool + result; order panel polls.
- Public evaluation token endpoint intentionally creates new test users; add quotas/rate limiting, token expiry, email verification and revocation in a production service. Current demo uses random tokens and password rotation on login.
- No actual payments, address geocoder, inventory or cross-contact validation. Single-restaurant cart is an explicit simplification. No shared checkout.
