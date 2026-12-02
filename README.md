# CampusBite

## 1. Project overview

**Order food from the restaurants on your campus, get it delivered, and let AI tell you what you might like next.**

CampusBite is a full-stack restaurant ordering and delivery application with three kinds of users, each with their own dashboard:

| Role | What they do |
|---|---|
| **Customer** | Browse restaurants and menus, fill a cart, check out, pay (simulated), track orders, rate and review, request refunds, see **My Order Insights** (AI-written summary and recommendations from their own order history) |
| **Restaurant owner** | Run restaurants and menus (with photos), accept/reject/prepare orders, assign delivery partners, handle refunds, read reviews, get automatic reminders for orders nobody has answered |
| **Delivery partner** | See assigned deliveries with pickup and drop-off details, accept or decline, pick up, deliver, and review their history |

An `ADMIN` role exists for operations (user listing, and it can act with restaurant authority); it is created from the command line, never through public sign-up.

## 2. Technology stack

| Layer | Technology |
|---|---|
| Frontend | HTML, CSS, vanilla JavaScript (no framework, no build step; a tiny Node script injects the API URL at deploy time) |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2 |
| Database | PostgreSQL (Supabase) |
| Auth | JWT (HS256) + bcrypt |
| AI | Google Gemini API (REST, called **only from the backend**) |
| Image storage | Supabase Storage (public bucket) in production, local disk in development |
| Background jobs | APScheduler (in-process) |
| Rate limiting | slowapi |
| Hosting | Render (API + static frontend; Netlify supported for the frontend) |
| Tests | pytest (against real PostgreSQL), Playwright-driven real Chromium |

## 3. Features

**Accounts and security**: registration/login, JWT access tokens, bcrypt, role-based access control on every endpoint, ownership checks (an owner can only touch their own restaurant), per-IP rate limiting, strict CSP, CORS allow-list, Row Level Security on every table, secret-scrubbing logs.

**Restaurants and menus**: owner-managed profiles, categories, dishes, availability toggles, food/cover photos; public search, filters (cuisine, price, vegetarian, availability), sorting and pagination; ratings and reviews.

**Ordering**: cart with live prices and one-restaurant-per-cart rule, saved addresses, checkout with server-side price/availability validation, dummy payment (success, failure, retry), a validated 10-status order lifecycle, cancellation, tracking timeline, reviews, refunds.

**Delivery**: assignment (manual or automatic), accept/decline, pickup, delivery, history and stats.

**Notifications**: in-app notifications for every order event, with an unread bell.

**My Order Insights (Gemini)**: favourite dishes and restaurants, spending summary (monthly chart), ordering patterns, a friendly AI-written summary, and recommendations picked from *real, currently available* menu items. Every number comes from SQL; the model's answer is validated before display; if Gemini is missing, busy or returns something unusable the page still works with rules-based text.

**Reminders**: an order that stays `PENDING` after payment for `REMINDER_AFTER_MINUTES` produces exactly one reminder to the restaurant owner (order id, restaurant, time waiting, required action).

**Operations**: request-correlated logging (text or JSON), centralized error handling, health endpoint, production configuration checks, Render blueprint.

## 4. Architecture

```
 Browser (static HTML/CSS/JS on Render Static / Netlify)
    │  HTTPS + Bearer JWT  (CORS: only FRONTEND_URL)         ── no secrets live here ──
    ▼
 FastAPI app (Render web service) ───────────────────────────────────────────────────────────────
    middleware:  CORS → security headers → request logging (request id) → NUL-byte guard → body-size limit → rate limit
    routers ──► services ──► SQLAlchemy models           (routers: thin; services: all business rules)
    │            ├─ order_lifecycle.py   the ONE state machine every status change goes through
    │            ├─ insights_service.py + gemini_client.py ──HTTPS──► Google Gemini API
    │            ├─ storage_service.py ─────────────────────HTTPS──► Supabase Storage (images)
    │            ├─ reminder_service.py ◄── APScheduler tick (every REMINDER_CHECK_INTERVAL_SECONDS)
    │            └─ notification_service.py (rows written in the same transaction as the event)
    ▼
 PostgreSQL on Supabase (psycopg2, SSL).  RLS enabled on every table: the public Data API is locked out.
```

Design decisions worth knowing:

- **One state machine.** `services/order_lifecycle.py` holds a single transition table (who may move an order from X to Y, and what must be true). Cart, orders, delivery, refunds and cancellations all call `transition()`, so rules cannot drift between endpoints. Every order response carries `actions` (what *this* user can do now) and the UI draws its buttons from it.
- **The server owns the money.** The cart stores only item ids and quantities; prices are read live. Orders snapshot names, unit prices and the delivery address, so later edits never rewrite history. Totals are recomputed at checkout (`expected_total` guards against stale screens).
- **Privacy by construction in the AI feature.** The customer id always comes from the JWT. Gemini receives anonymised aggregates only (no name, e-mail, phone or address). Item and restaurant names are treated as untrusted text. The answer is validated (structure, length, no markup or links, item ids must belong to the candidate list, quoted numbers must appear in the supplied data) and recommendation details are always read back from the database.
- **Failure-tolerant integrations.** Gemini: timeout, 429, 5xx, safety blocks, invalid JSON and API-shape changes (it steps down through the documented request styles and an optional fallback model) all degrade to rules-based insights, with a short back-off so an outage isn't hammered and a cache so unchanged data doesn't cost an API call. Supabase Storage: one retry on network errors, then a clean 502 that leaves the database and the old image untouched.
- **Idempotent background work.** Reminder de-duplication is a database unique constraint, not memory, so restarts and overlapping runs cannot double-send.
- **Concurrency.** Order mutations take a row lock (`SELECT … FOR UPDATE`); placing an order locks the cart, so double-clicks and races have exactly one winner.

## 5. Database schema

Created automatically at start-up (`AUTO_CREATE_TABLES=true`); 16 tables, all with Row Level Security enabled.


```
users                                   restaurants
  id PK                                   id PK
  email  UNIQUE (stored lowercase)        owner_id  FK→users.id ON DELETE CASCADE
  hashed_password  (bcrypt)               name, cuisine_type, address   NOT NULL
  full_name, phone                        description, phone, image_url
  role  ENUM user_role                    opening_time, closing_time  (TIME)
  profile_picture_url                     is_open  BOOL default true
  is_active  BOOL default true            created_at, updated_at  (timestamptz)
  created_at, updated_at                  UNIQUE (owner_id, name)

menu_categories                         menu_items
  id PK                                   id PK
  restaurant_id FK→restaurants CASCADE    restaurant_id FK→restaurants ON DELETE CASCADE
  name  NOT NULL, description             category_id   FK→menu_categories ON DELETE SET NULL
  display_order int default 0             name NOT NULL, description (≤500)
  created_at, updated_at                  price NUMERIC(10,2)  CHECK (price >= 0)
  UNIQUE (restaurant_id, name)            image_url, prep_time_minutes (CHECK > 0)
                                          is_available default true, is_vegetarian default false
                                          created_at, updated_at
                                          UNIQUE (restaurant_id, name)
```
`user_role` = `CUSTOMER | RESTAURANT_OWNER | DELIVERY_PARTNER | ADMIN`.

Indexes (besides PKs and the unique constraints above):
`users(role, is_active)` · `restaurants(owner_id)`, `(name)`, `(cuisine_type)`, `(is_open, cuisine_type)` · `menu_categories(restaurant_id)` · `menu_items(restaurant_id)`, `(category_id)`, `(name)`, `(price)`, `(restaurant_id, is_available)`, `(restaurant_id, price)`.

#### Added for ordering
**No existing table was altered.** Ten new tables are created automatically at startup (`AUTO_CREATE_TABLES`), so an existing Part 1 database upgrades in place:

```
addresses            user_id→users CASCADE; label, recipient_name, phone, address_line, landmark, pincode, is_default
carts                user_id→users UNIQUE (one cart per user); restaurant_id→restaurants SET NULL
cart_items           cart_id→carts CASCADE, menu_item_id→menu_items CASCADE, quantity CHECK > 0; UNIQUE(cart_id, menu_item_id)
orders               order_number UNIQUE; customer_id→users RESTRICT; restaurant_id→restaurants RESTRICT; delivery_partner_id→users SET NULL;
                     address_id→addresses SET NULL; status ENUM order_status; payment_status ENUM payment_status; payment_method;
                     subtotal, delivery_fee, tax_amount, total_amount NUMERIC(10,2) (total CHECK ≥ 0); delivery_name/phone/address/landmark (snapshot);
                     notes, rejection_reason, cancellation_reason; paid_at, assigned_at, delivery_accepted_at, delivered_at
                     indexes: (customer_id, created_at), (restaurant_id, status, created_at), (delivery_partner_id, status), status
order_items          order_id→orders CASCADE; menu_item_id→menu_items SET NULL; item_name, unit_price, quantity CHECK > 0, line_total (snapshot)
order_status_events  order_id→orders CASCADE; from_status, to_status, note, changed_by_id→users SET NULL, actor_role, created_at  (tracking timeline + audit trail)
payments             order_id→orders CASCADE; amount, method ENUM payment_method, status, transaction_ref UNIQUE, failure_reason  (one row per attempt)
refunds              order_id→orders UNIQUE CASCADE; customer_id, restaurant_id; amount, reason, status ENUM refund_status, rejection_reason, decided_by_id, decided_at
reviews              order_id→orders UNIQUE CASCADE; customer_id, restaurant_id; rating CHECK 1..5, comment; index (restaurant_id, created_at)
notifications        user_id→users CASCADE; type, title, message, order_id→orders SET NULL, is_read; index (user_id, is_read, created_at)
```
Enums added: `order_status`, `payment_status`, `payment_method`, `refund_status`.

**Behaviour changes to Part 1** (all additive except the first):
- A restaurant that has orders can no longer be deleted (**409**, "mark it closed instead"): order history must outlive it. Restaurants without orders delete exactly as before. Deleting a *menu item* is still allowed; past orders keep their snapshot.
- `RestaurantOut` gained `rating_avg` and `rating_count`.
- Delivery partners now land on `delivery-dashboard.html` after login (previously the profile page).

### Part 3 additions
```
order_reminders   order_id→orders CASCADE; status, since (the update the reminder refers to), minutes_waiting, created_at;
                  UNIQUE (order_id, status, since)  ← guarantees one reminder per unchanged order, even across restarts/instances
insight_cache     user_id→users UNIQUE CASCADE; input_hash (hash of the customer's own statistics + model), ai_status, payload JSONB, created_at
                  (saves Gemini calls while data is unchanged; failures are cached briefly as a back-off)
```
**Row Level Security.** Supabase publishes every `public` table through its Data API using the *public* anon key. At start-up the app enables RLS on every table and creates **no policies**, which means that API (and any other non-owner role) can read and write nothing. The backend connects as the database owner, which bypasses RLS, so it is unaffected. This is verified by a test and by probing with a non-owner role (0 rows visible, writes denied). If your database user does not own the tables, run `scripts/supabase_enable_rls.sql` once in the Supabase SQL editor.


### Roles and permissions

| Capability | Anonymous | CUSTOMER | RESTAURANT_OWNER | DELIVERY_PARTNER | ADMIN |
|---|:-:|:-:|:-:|:-:|:-:|
| Browse restaurants, menus, categories | ✓ | ✓ | ✓ | ✓ | ✓ |
| Own profile, avatar, password | – | ✓ | ✓ | ✓ | ✓ |
| Create restaurant | – | – | ✓ | – | – |
| Edit/delete **own** restaurant, categories, items | – | – | ✓ | – | ✓ (any) |
| List all users | – | – | – | – | ✓ |
| Cart, addresses, place/pay/cancel own orders, review, request refund | – | ✓ | – | – | – |
| See & manage orders of own restaurants (accept/reject/prepare/ready/assign, refunds) | – | – | ✓ (paid orders only) | – | ✓ |
| See & update own assigned deliveries | – | – | – | ✓ | – |
| My Order Insights (Gemini, own data only) | – | ✓ | – | – | – |
| Notifications inbox | – | ✓ | ✓ | ✓ | ✓ |

Rules enforced server-side on every request: the user is re-loaded from the database (so deactivation and role changes apply immediately; the `role` claim in the token is never trusted), and resource ownership is checked in the service layer. `ADMIN` cannot be selected at registration.

## 6. API documentation


Errors always use one shape: `{"error": {"code": "...", "message": "...", "details": [...] | null}}`.
Auth: `Authorization: Bearer <access_token>`. Paginated endpoints return `{items, total, page, page_size, pages}` and accept `page` (≥1) and `page_size` (1–100, default 12).

### `/auth`
| Method | Path | Auth | Description | Success |
|---|---|---|---|---|
| POST | `/auth/register` | – | Create account `{email, password, full_name, phone?, role?}`; returns token + user. Role: CUSTOMER (default), RESTAURANT_OWNER, DELIVERY_PARTNER. Limited to 5/min/IP. | 201 |
| POST | `/auth/login` | – | `{email, password}` → `{access_token, token_type, expires_in, user}`. Limited to 10/min/IP. | 200 |
| GET | `/auth/me` | any | Validate token, return current user | 200 |
| POST | `/auth/logout` | any | Stateless; the client discards its token | 204 |

### `/users`
| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/users/me` | any | Own profile |
| PATCH | `/users/me` | any | Update `full_name`, `phone` (role/email cannot be changed) |
| POST | `/users/me/avatar` | any | Upload profile picture (multipart `file`; JPEG/PNG/WebP ≤ 5 MB) |
| DELETE | `/users/me/avatar` | any | Remove profile picture |
| POST | `/users/me/password` | any | `{current_password, new_password}` |
| GET | `/users?q=&role=` | ADMIN | Paginated user list |

### `/restaurants`
| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/restaurants` | – | Query: `q` (name/cuisine/description), `cuisine_type`, `is_open`, `sort_by` (`name`\|`created_at`\|`cuisine_type`), `order` (`asc`\|`desc`), `page`, `page_size` |
| GET | `/restaurants/cuisines` | – | Distinct cuisine names |
| GET | `/restaurants/mine` | OWNER | Own restaurants |
| GET | `/restaurants/{id}` | – | Details incl. `item_count` |
| POST | `/restaurants` | OWNER | Create (owner = token user) → 201 |
| PATCH | `/restaurants/{id}` | owner of it / ADMIN | Partial update |
| POST | `/restaurants/{id}/image` | owner of it / ADMIN | Cover photo (multipart `file`) |
| DELETE | `/restaurants/{id}` | owner of it / ADMIN | Cascades to categories and items → 204 |

### `/categories`
| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/categories?restaurant_id=` | – | Categories of a restaurant, in `display_order` |
| POST | `/categories` | owner of `restaurant_id` | `{restaurant_id, name, description?, display_order?}` → 201 |
| PATCH | `/categories/{id}` | owner | Rename / reorder |
| DELETE | `/categories/{id}` | owner | Items are kept and become uncategorized → 204 |

### `/menu`
| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/menu` | – | Query: `q` (name/description), `restaurant_id`, `category_id`, `min_price`, `max_price`, `is_available`, `is_vegetarian`, `sort_by` (`name`\|`price`\|`created_at`), `order`, `page`, `page_size`. `min_price > max_price` → 400 |
| GET | `/menu/{id}` | – | One item (includes `restaurant_name`, `category_name`) |
| POST | `/menu` | owner of `restaurant_id` | `{restaurant_id, name, price, category_id?, description?, is_available?, is_vegetarian?, prep_time_minutes?}` → 201. Category must belong to the same restaurant. |
| PATCH | `/menu/{id}` | owner | Partial update (`category_id: null` un-categorizes) |
| PATCH | `/menu/{id}/availability` | owner | `{is_available: bool}` |
| POST | `/menu/{id}/image` | owner | Food photo (multipart `file`) |
| DELETE | `/menu/{id}` | owner | Also deletes the image → 204 |

### Other
`GET /health` → 200 `{"status":"ok","database":"connected"}`, or 503 if the database is unreachable.
Status codes used: 200, 201, 204, 400, 401, 403, 404, 405, 409 (duplicates), 413 (too large), 415 (bad image), 422 (validation), 429 (rate limit), 503.

### Ordering, delivery, reviews, refunds and notifications


### Order lifecycle (orders, payments, delivery, refunds)

```
PENDING ──owner──► ACCEPTED ──owner──► PREPARING ──owner──► READY_FOR_PICKUP ──partner──► OUT_FOR_DELIVERY ──partner──► DELIVERED
   │ └─owner (reason)─► REJECTED            │                                                                              │
   └────customer────► CANCELLED ◄──customer─┘ (only while PENDING or ACCEPTED)                      customer (≤ 7 days) ▼
                                                                         REFUNDED ◄─owner approves─ REFUND_REQUESTED ─owner rejects─► DELIVERED
```
All transitions live in one table in `services/order_lifecycle.py` and every endpoint goes through `transition()`, so the rules are identical everywhere:
- Wrong actor → **403** (e.g. customer sets ACCEPTED). Valid actor, wrong moment → **409 `invalid_transition`** with the allowed targets.
- Preconditions: accepting needs a paid order; rejecting needs a reason; pickup/delivery need the assigned partner to have **accepted** the delivery (and the food to be READY).
- Rejecting or cancelling a paid order refunds the payment automatically. Orders are only visible to the restaurant **after payment succeeds**.
- Concurrent actions are serialized with a row lock (`SELECT … FOR UPDATE`), so cancel-vs-accept races have exactly one winner.
- Every order response includes `actions`: what *this user* can do *right now*. The UI renders its buttons from that list.

### Money
Prices are never taken from the client: the cart stores only `menu_item_id` + quantity and reads **live** prices; the order copies name/unit price/totals as a snapshot. `subtotal + delivery fee (₹20, free from ₹500 subtotal) + GST (5%)` is computed by `utils/money.py` (all configurable). `POST /orders` accepts `expected_total`; if the server total differs → **409 `price_changed`**.

### Cart `/cart` (CUSTOMER)
| Method | Path | Description |
|---|---|---|
| GET | `/cart` | Items with live prices/availability, `subtotal`, `delivery_fee`, `tax_amount`, `total_amount`, `can_checkout`, `issues` |
| POST | `/cart/items` | `{menu_item_id, quantity=1, replace_cart=false}` → 201. **409 `cart_restaurant_conflict`** if the cart holds another restaurant's items (one restaurant per cart) unless `replace_cart` is true. 409 `item_unavailable`, 400 over max quantity (20) |
| PATCH | `/cart/items/{menu_item_id}` | `{quantity}` (absolute) **or** `{delta}` (+1/−1); result 0 removes the item |
| DELETE | `/cart/items/{menu_item_id}` · `/cart` | Remove one item · clear the cart |

### Addresses `/addresses` (CUSTOMER)
`GET /addresses` · `POST` (first address becomes default; max 10) · `PATCH /{id}` (`is_default: true` moves the default) · `DELETE /{id}`. Other users' addresses return 404. Orders keep their own address snapshot.

### Orders `/orders`
| Method | Path | Who | Description |
|---|---|---|---|
| POST | `/orders` | CUSTOMER | `{address_id, notes?, expected_total?}` → 201 PENDING order from the cart (cart emptied; double-submit safe). 400 empty cart/bad address, 409 closed restaurant / unavailable item / price changed. Rate limited (20/min) |
| GET | `/orders` | CUSTOMER, OWNER, ADMIN | Role-scoped list. Query: `status` (repeatable), `payment_status`, `restaurant_id`, `q` (order no., customer or restaurant name), `date_from`, `date_to` (inclusive, campus timezone), `sort_by` (`created_at`\|`total_amount`), `order`, `page`, `page_size` |
| GET | `/orders/stats` | CUSTOMER, OWNER, ADMIN | Counts by status, active/pending/today, sales + average order value + rating + pending refunds (owner) or total spent (customer). Same date/restaurant filters |
| GET | `/orders/{id}` | customer · owner of the restaurant (once paid) · assigned partner · admin | Full detail: items, totals, address snapshot, tracking **history**, payments, refund, review, partner, `actions`. Everyone else gets 404 |
| POST | `/orders/{id}/cancel` | CUSTOMER | `{reason?}`; only PENDING/ACCEPTED; paid orders are refunded |
| PATCH | `/orders/{id}/status` | OWNER, ADMIN | `{status, reason?}` for ACCEPTED, REJECTED (reason required), PREPARING, READY_FOR_PICKUP |
| POST | `/orders/{id}/assign` | OWNER, ADMIN | `{delivery_partner_id?}`: assign (or reassign) a partner to an accepted order; omit the id and the backend picks the least-busy active partner |

### Payments `/payments` (DUMMY gateway, CUSTOMER)
| Method | Path | Description |
|---|---|---|
| POST | `/payments/orders/{id}/pay` | `{method: CARD\|UPI\|WALLET, outcome: SUCCESS\|FAILURE}` → `{payment, order_status, payment_status, message}`. FAILURE records a failed attempt (retry allowed); SUCCESS marks the order paid and notifies the restaurant. 409 if already paid / not pending. Rate limited (20/min) |
| GET | `/payments/orders/{id}` | All payment attempts for the order |

No card data is ever collected. **Replace `payment_service.pay()` with a real provider and set `DUMMY_PAYMENTS_ENABLED=false` before going live**, otherwise customers could mark their own orders as paid (when disabled the endpoint returns 503). Payment status values: `PENDING`, `SUCCESS`, `FAILED`, `REFUNDED`.

### Deliveries `/deliveries`
| Method | Path | Who | Description |
|---|---|---|---|
| GET | `/deliveries/partners` | OWNER, ADMIN | Active delivery partners + current workload (for assignment) |
| GET | `/deliveries` | PARTNER | `scope`: `assigned` (awaiting your acceptance) · `active` · `completed` · `all` (history); filters `status` (repeatable), `date_from`, `date_to`, `q`; paginated |
| GET | `/deliveries/stats` | PARTNER | awaiting_acceptance, active, out_for_delivery, completed, completed_today, total_assigned |
| GET | `/deliveries/{order_id}` | PARTNER (own) | Pickup restaurant details + customer name/phone/address/landmark/notes + items |
| POST | `/deliveries/{order_id}/accept` | PARTNER | Accept an assignment (required before pickup) |
| POST | `/deliveries/{order_id}/decline` | PARTNER | `{reason?}`; the order becomes unassigned and the owner is notified |
| PATCH | `/deliveries/{order_id}/status` | PARTNER | `{status: OUT_FOR_DELIVERY \| DELIVERED}` (pickup requires READY_FOR_PICKUP) |

A partner's phone number is shown to the customer only after the partner accepts.

### Reviews `/reviews`
`POST /reviews` `{order_id, rating 1-5, comment?}` (CUSTOMER, order must be DELIVERED, **one per order** → 409) · `GET /reviews/mine` · `GET /reviews?restaurant_id=&rating=` (public; reviewer shown as "Rohan G.") · `GET /reviews/summary?restaurant_id=` (public average + 1–5 distribution) · `GET /reviews/owner?restaurant_id=&rating=` and `GET /reviews/owner/summary` (owner). `GET /restaurants` and `/restaurants/{id}` now also return `rating_avg` and `rating_count`.

### Refunds `/refunds`
| Method | Path | Who | Description |
|---|---|---|---|
| POST | `/refunds` | CUSTOMER | `{order_id, reason (≥5 chars)}`: only for DELIVERED paid orders within 7 days, once per order. Order → REFUND_REQUESTED |
| GET | `/refunds?status=&restaurant_id=` | CUSTOMER, OWNER | Customers: own requests; owners: requests for their restaurants |
| GET | `/refunds/{id}` | same | One request |
| POST | `/refunds/{id}/approve` | OWNER, ADMIN | Order → REFUNDED, payment → REFUNDED, customer notified |
| POST | `/refunds/{id}/reject` | OWNER, ADMIN | `{reason (≥5 chars)}`: order returns to DELIVERED, payment unchanged; the customer sees the reason and can't re-request |

### Notifications `/notifications` (any logged-in user)
`GET /notifications?unread_only=&page=` · `GET /notifications/unread-count` · `PATCH /notifications/{id}/read` · `POST /notifications/read-all`. Created in the same transaction as the event that caused them:

| Event | Recipient(s) |
|---|---|
| Order placed | customer (`ORDER_PLACED`) |
| Payment succeeded / failed | customer; on success the restaurant owner gets `NEW_ORDER` |
| Accepted / rejected / preparing | customer |
| Ready for pickup | customer + assigned partner |
| Delivery partner assigned (or reassigned) | customer + partner (previous partner on reassignment) |
| Partner accepted / declined | restaurant owner |
| Out for delivery / delivered | customer + restaurant owner |
| Cancelled by customer | restaurant owner (if paid) + assigned partner |
| Refund requested | restaurant owner |
| Refund approved / rejected | customer |
| New review | restaurant owner |

### Insights `/insights` (Gemini, CUSTOMER only)
| Method | Path | Description |
|---|---|---|
| GET | `/insights/me?refresh=false` | "My Order Insights" for the **authenticated customer only** (there is no user-id parameter). Returns `facts` (exact, rule-built sentences such as *"You ordered Paneer Tikka 5 times this month."*), `summary` (orders, total/average/monthly spend), `top_items`, `top_items_this_month`, `favorite_restaurants`, `monthly_spend` (6 months), `patterns` (busiest day/time slot, vegetarian share, repeat rate) and `ai`. Rate limited (6/min). |

`ai` = `{status, source, cached, model, message, summary, patterns[], recommendations[], disclaimer}`:

| `ai.status` | Meaning |
|---|---|
| `ok` / `partial` | Gemini answered and passed validation (`partial`: some parts were dropped by validation) |
| `not_configured` | No `GEMINI_API_KEY`: rules-based text and recommendations (`source: "rules"`) |
| `rate_limited`, `unavailable`, `blocked`, `invalid_response` | Gemini was busy / down / refused / returned something unusable: rules-based text plus a friendly `message`; retried after a short back-off |
| `no_data` | The customer has no paid orders yet (Gemini is not called) |

The endpoint always returns **200** with the statistics when the customer is authenticated; AI trouble never becomes an error page. `refresh=true` ignores a cached AI answer (never the back-off after a failure).

### Health `GET /health`
`200 {"status":"ok","database":"connected","version","environment","services":{"storage":"local|supabase","gemini_configured":bool,"reminders_running":bool}}`, or `503 {"status":"degraded","database":"unreachable"}`. Reports which integrations are configured, never their keys. Used as Render's health check.

### Error format and status codes
Every error: `{"error": {"code", "message", "details", "request_id"}}`; the same id is in the `X-Request-ID` response header and in the server log line. Statuses used: 200, 201, 204, 400 (also NUL characters), 401, 403, 404, 405, 409 (conflicts, invalid status transition, cart/price/availability conflicts), 413, 415, 422, 429, 502 (image storage down), 503 (database unavailable, payments disabled).

### Ordering design notes
- Unpaid orders never expire automatically; the customer can pay or cancel them. Add an expiry job if you want stale unpaid orders cleaned up.
- Notifications are in-app only and the UI polls every 20–30 s (no WebSockets/push yet). Email/SMS/push would hook into `notification_service.notify()`.
- Delivery partners have no availability toggle or location; auto-assign picks the active partner with the fewest live deliveries.
- Order detail returns **404** (not 403) to people who aren't allowed to see it, so order IDs can't be probed.
- The dummy gateway refunds instantly. A real provider needs an asynchronous refund flow with webhooks.

## Security notes

- **Passwords**: bcrypt (cost 12), 8–72 chars with a letter and a number; hashes never leave the server; login does a constant-work comparison and returns one generic error to avoid user enumeration.
- **JWT**: HS256, secret from environment (≥32 chars enforced), algorithm pinned on decode (rejects `alg=none`), `exp`/`iat`/`jti`/`type` claims, 60-minute default lifetime. Tested against expired, tampered, wrong-key, wrong-type and forged-role tokens.
- **Authorization**: role guards as dependencies + ownership checks in services. Mass assignment is blocked: request schemas don't contain `role`, `owner_id`, `is_active`.
- **Input**: Pydantic validation on every body/query; LIKE wildcards in searches are escaped; sort fields are whitelisted; uploads are verified as real images, re-encoded (strips metadata/payloads), size-limited, stored under random names.
- **Transport/browser**: CORS restricted to `CORS_ORIGINS` (no wildcard); security headers (`nosniff`, `X-Frame-Options`, HSTS in production); strict CSP `<meta>` on every page (no inline scripts or styles); all dynamic frontend output is HTML-escaped; `?next=` redirects only accept local page names.
- **Rate limiting**: global default plus tighter limits on login and registration, per client IP. Behind a reverse proxy, run uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy ip>` so the real client IP is used.
- **Secrets**: only in `backend/.env` (git-ignored). The frontend holds no secrets; `config.js` has just the public API URL.

**Trade-off to know about:** the JWT is kept in `localStorage` (readable by scripts on the page). The CSP and escaping mitigate XSS, but if you need stronger protection, move to an HttpOnly, SameSite cookie plus CSRF protection. Logout is client-side (token discarded) because access tokens are stateless; add a `jti` denylist if you need server-side revocation.

## 7. Folder structure

```
campusbite/
├── backend/
│   ├── main.py                    # app factory: middleware, routers, lifespan (config checks, scheduler, storage bootstrap), /health
│   ├── config.py                  # typed settings; SecretStr for secrets; production configuration checks
│   ├── database.py                # engine, session, init_db, Row Level Security
│   ├── models/                    # user, restaurant, menu_category, menu_item | address, cart, order(+items,events), payment, refund,
│   │                              #   review, notification, enums | reminder, insight
│   ├── schemas/                   # Pydantic request/response models
│   ├── routers/                   # auth, users, restaurants, categories, menu | cart, addresses, orders, payments, deliveries,
│   │                              #   reviews, refunds, notifications | insights
│   ├── services/                  # business logic (order_lifecycle.py = the state machine), gemini_client.py, insights_service.py,
│   │                              #   storage_service.py (local + Supabase), reminder_service.py, scheduler.py, ...
│   ├── middleware/                # auth.py (JWT, roles), security.py (headers, size limit, NUL guard), request_logging.py
│   ├── utils/                     # security (bcrypt/JWT), logging_config (redaction), exception handlers, pagination, money, dates
│   ├── scripts/create_admin.py    # create an ADMIN user
│   ├── tests/                     # 217 pytest tests (+ fakes.py: local stand-ins for Gemini and Supabase Storage)
│   ├── requirements.txt   .env.example   uploads/ (local backend only)
├── frontend/                      # 29 static pages, css/styles.css, js/ (35 files; js/env.js is overwritten at deploy time), assets/
├── e2e/                           # Playwright suites: e2e.mjs (Part 1), e2e-part2.mjs, e2e-part3.mjs + run-part3.sh (production rehearsal)
├── scripts/
│   ├── build-frontend.mjs         # builds dist/: injects API_URL, rewrites each page's CSP, writes _headers
│   └── supabase_enable_rls.sql
├── render.yaml                    # Render blueprint: API (web) + frontend (static)
├── netlify.toml                   # alternative static host for the frontend
└── README.md
```

## 8. Installation instructions

Prerequisites: Python 3.12, Node 20 (only for the build script and the browser tests), PostgreSQL 14+ (local) **or** a Supabase project.

```bash
git clone <your repository> campusbite && cd campusbite/backend
python -m venv .venv && source .venv/bin/activate         # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                       # then edit it, see section 9
python -c "import secrets; print(secrets.token_urlsafe(64))"   # paste into JWT_SECRET_KEY
```

Database: either create a free Supabase project (Project Settings → Database → Connection string → **Session pooler**, URL-encode the password, `DB_SSLMODE=require`) or use a local database (`DATABASE_URL=postgresql://user:pass@localhost:5432/campusbite`, `DB_SSLMODE=prefer`). Tables are created on first start.

## 9. Environment variables

Set these in `backend/.env` locally and in the Render dashboard in production. **Never commit `.env`.** Only the first group is required to start the app.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `DATABASE_URL` | **yes** | – | Supabase/PostgreSQL connection string (`postgres://` and `postgresql://` both accepted) |
| `JWT_SECRET_KEY` | **yes** | – | ≥ 32 random characters; the app refuses to start otherwise |
| `FRONTEND_URL` | **yes in production** | – | Deployed frontend origin; added to the CORS allow-list. The app refuses to start in production without it |
| `GEMINI_API_KEY` | for AI insights | empty | Google AI Studio key. Empty ⇒ rules-based insights. Backend only |
| `SUPABASE_URL` | with `STORAGE_BACKEND=supabase` | – | `https://<project-ref>.supabase.co` |
| `SUPABASE_KEY` | with `STORAGE_BACKEND=supabase` | – | Service-role / secret key. Backend only: it can read and write your whole project |
| `ENVIRONMENT` | | `development` | `production` hides `/docs`, enables HSTS and validates configuration |
| `STORAGE_BACKEND` | | `local` | `local` or `supabase` (use `supabase` in production: local disks are wiped on redeploy) |
| `SUPABASE_BUCKET` | | `campusbite-images` | Public bucket; created automatically if missing |
| `CORS_ORIGINS` | | `http://localhost:5500,http://127.0.0.1:5500` | Extra allowed origins (local development) |
| `DB_SSLMODE` | | `prefer` | Use `require` for Supabase |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | | 5, 5 | Connection pool |
| `AUTO_CREATE_TABLES` | | `true` | Create missing tables at start-up |
| `ENABLE_RLS` | | `true` | Enable Row Level Security (deny-all for API roles) at start-up |
| `GEMINI_MODEL` | | `gemini-3.8-flash` | Model name; they change, check https://ai.google.dev/gemini-api/docs/models |
| `GEMINI_FALLBACK_MODEL` | | empty | Second model tried when the first is unavailable |
| `GEMINI_TIMEOUT_SECONDS`, `GEMINI_MAX_OUTPUT_TOKENS` | | 20, 1200 | |
| `INSIGHTS_CACHE_MINUTES`, `INSIGHTS_ERROR_BACKOFF_SECONDS` | | 30, 120 | Reuse of AI answers; pause after a Gemini failure |
| `REMINDERS_ENABLED` | | `true` | Run the background reminder job |
| `REMINDER_AFTER_MINUTES`, `REMINDER_CHECK_INTERVAL_SECONDS` | | 10, 60 | Stale-order threshold; how often to check |
| `LOG_LEVEL`, `LOG_FORMAT`, `LOG_FILE` | | `INFO`, `text`, empty | `LOG_FORMAT=json` for hosted platforms; optional rotating file |
| `ACCESS_TOKEN_EXPIRE_MINUTES`, `JWT_ALGORITHM` | | 60, `HS256` | |
| `RATE_LIMIT_ENABLED` and `RATE_LIMIT_DEFAULT/LOGIN/REGISTER/ORDER/PAYMENT/UPLOAD/INSIGHTS` | | on; 120, 10, 5, 20, 20, 20, 6 per minute | Per client IP |
| `MAX_UPLOAD_MB`, `UPLOAD_DIR`, `STORAGE_TIMEOUT_SECONDS` | | 5, `uploads`, 15 | Image limits |
| `DELIVERY_FEE`, `FREE_DELIVERY_ABOVE`, `TAX_RATE_PERCENT`, `MAX_ITEM_QUANTITY`, `REFUND_WINDOW_DAYS`, `APP_TIMEZONE` | | 20, 500, 5, 20, 7, `Asia/Kolkata` | Ordering rules; the timezone drives date filters and insight months |
| `DUMMY_PAYMENTS_ENABLED` | | `true` | Simulated payments. Set `false` once a real gateway replaces `payment_service.pay()` |

Frontend build-time variable: `API_URL` (the deployed backend URL), read by `scripts/build-frontend.mjs`.

## 10. Local development

```bash
# terminal 1: backend
cd backend && source .venv/bin/activate
uvicorn main:app --reload --port 8000          # http://localhost:8000/health   http://localhost:8000/docs

# terminal 2: frontend (any static server)
cd frontend && python -m http.server 5500      # http://localhost:5500
```
Without a `GEMINI_API_KEY` the insights page runs on rules-based text; without Supabase credentials images are stored in `backend/uploads/`. To try the real services locally, put the keys in `backend/.env`.

Create an admin: `cd backend && python -m scripts.create_admin admin@campus.edu "Campus Admin"`.

**Tests**
```bash
# backend: needs an empty PostgreSQL database (tables are dropped and recreated!)
createdb campusbite_test
cd backend && TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/campusbite_test pytest -q
```
The backend suite starts **local fake Gemini and Supabase Storage servers** (`tests/fakes.py`) that speak the same HTTP protocol, check the headers the app must send, record requests and inject failures, so the real client code runs end to end.

```bash
# browser suites (real Chromium), backend on :8000 and frontend on :5500 running on a fresh database,
# started with RATE_LIMIT_DEFAULT=5000/minute RATE_LIMIT_REGISTER=200/minute
cd e2e && npm install && node e2e.mjs && node e2e-part2.mjs

# Part 3 = production rehearsal: boots the EXACT start command from render.yaml with ENVIRONMENT=production,
# serves the built dist/ from a different origin (real CORS), steers fake Gemini/Supabase, then runs e2e-part3.mjs
bash e2e/run-part3.sh
```
Logs go to stdout. `LOG_FORMAT=json LOG_FILE=app.log` gives searchable files; every request line has a method, path (never the query string), status, duration, client and `request id`, and the same id appears in error responses. Passwords, JWTs, API keys and URL credentials are scrubbed from every line, including tracebacks.

## 11. Deployment

Target setup: **frontend** static site, **backend** FastAPI on Render, **database** Supabase PostgreSQL, **images** Supabase Storage.

### Step 1: Supabase
1. Create a project. Note the **Project URL** (`https://<ref>.supabase.co`).
2. *Project Settings → Database → Connection string → Session pooler* → this is your `DATABASE_URL` (URL-encode the password).
3. *Project Settings → API Keys* → copy the **secret / service-role key** → `SUPABASE_KEY`. Treat it like a root password.
4. Storage: nothing to do; the app creates the public `campusbite-images` bucket at start-up (or create it yourself as **public**).
5. Tables are created and Row Level Security is enabled automatically on first start.

### Step 2: Gemini
Create a key at https://aistudio.google.com/apikey → `GEMINI_API_KEY`. Check the model name in `GEMINI_MODEL` against https://ai.google.dev/gemini-api/docs/models and set `GEMINI_FALLBACK_MODEL` to a second model for resilience.

### Step 3: Backend and frontend on Render (Blueprint)
1. Push the repository to GitHub.
2. Render dashboard → **New → Blueprint** → select the repository. `render.yaml` defines both services.
3. Fill in the prompted variables for **campusbite-api**: `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_KEY`, `GEMINI_API_KEY`, `FRONTEND_URL`. (`JWT_SECRET_KEY` is generated for you; the rest have safe defaults.) For **campusbite-web** set `API_URL`.
   - Chicken-and-egg: Render shows each service's URL only after creation. Create the services, copy the two URLs, then set `FRONTEND_URL` (API) = the web URL and `API_URL` (web) = the API URL, and redeploy both.
4. The API's start command is `uvicorn main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*' --no-access-log`; the health check is `/health`.
5. Open the frontend URL, register, and go through the checklist below.

**Frontend on Netlify instead**: connect the repository, set the environment variable `API_URL`; `netlify.toml` already contains the build command (`node scripts/build-frontend.mjs`) and publish directory (`dist`). Then set the backend's `FRONTEND_URL` to the Netlify URL.

### Post-deploy checklist
- `GET <api>/health` returns `{"status":"ok","database":"connected", … "services":{"storage":"supabase","gemini_configured":true,"reminders_running":true}}`.
- `<api>/docs` returns 404 (disabled in production).
- Register one account per role, upload a profile photo (it should be served from `…supabase.co/storage/v1/object/public/…`), place and pay a test order, open **My Order Insights** after a few orders.
- Render logs show `Starting CampusBite … environment=production` and **no** `Configuration:` warnings you did not expect.

### Production notes
- **Free-tier sleep.** Render's free web service spins down when idle, so the in-process scheduler (reminders) only runs while the service is awake and the first request after a nap is slow. Use a paid instance (or an external uptime pinger on `/health`) if reminders matter.
- **One process.** `WEB_CONCURRENCY=1` is set because the scheduler lives in the app. If you scale out, reminders stay correct (the database de-duplicates them) but each instance runs its own check.
- **Payments are simulated** (`DUMMY_PAYMENTS_ENABLED=true`). The start-up log warns about it in production.
- **Secrets** live only in the Render dashboard. The built frontend contains just the API URL (a deploy test scans every published file for the keys).
- **CORS** allows exactly `FRONTEND_URL` (+ `CORS_ORIGINS`); the app will not start in production without `FRONTEND_URL`.
- **Schema changes.** `AUTO_CREATE_TABLES` only creates missing tables. Introduce Alembic migrations before altering existing tables on live data.
- **Images** are public by URL (unguessable names). Orphaned files are possible if a delete fails while Supabase is down (logged).

## What was tested

| Suite | Count | Scope |
|---|---|---|
| Backend (pytest, real PostgreSQL) | **217** | Auth, JWT edge cases (expired/forged/alg-none), RBAC **matrix of every endpoint × every role** (fails if a route is added without being classified), restaurant/menu CRUD, search/filter/sort/pagination, cart, addresses, orders, dummy payment (fail/retry/success), the full lifecycle with invalid transitions, concurrency races, delivery assignment and updates, reviews, refunds, notifications for every event, **Gemini** (privacy of what is sent, caching, request-style ladder, fallback model, 429/5xx/timeout/auth/safety/garbage, validation that drops unsafe or invented content, back-off), **reminders** (content, once-only, concurrent ticks, real scheduler), **Supabase Storage** (headers, permissions, replace/delete cleanup, 502 on failures, retry, cascade cleanup), **logging** (secret redaction, request ids, no query strings), **database error mapping**, production configuration, RLS |
| Browser, Part 1 | 97 | Auth, route guards, owner menu management, search/filters, XSS, tokens, CORS, CSP, mobile |
| Browser, Part 2 | 112 | The full cart → payment → owner → delivery partner → review → refund journey, notifications, filters |
| Browser, Part 3 (production rehearsal) | 75 | Production-mode behaviour, insights with a steerable fake Gemini (success, 500, 429, garbage, recovery), image uploads through fake Supabase Storage (including outage), a real scheduler-driven reminder, all dashboards, **every page for every role at desktop and 390 px** (no overflow, no console/CSP errors, no `undefined`/`NaN` on screen), a scan proving no secret is in the deployed frontend, and an audit of the real JSON log file |

**What was NOT verified against the real services** (this project was built in a sandbox that cannot reach them): the live Gemini API, a live Supabase project (database, Storage) and an actual Render deployment. The code follows the services' current documented REST protocols and is exercised against faithful local stand-ins; run `/health`, upload a photo and open My Order Insights once on your own accounts to confirm keys, region/SSL and model names. Nothing is deployed, so there are no live links.

## Known limitations

- Payments are simulated; there is no real gateway, webhooks or asynchronous refunds.
- Gemini model names change over time. `GEMINI_MODEL` defaulting to `gemini-3.8-flash` comes from Google's current documentation but must be valid for your key; configure `GEMINI_FALLBACK_MODEL`. Google labels the `generateContent` API "legacy" in favour of a newer Interactions API; the client is isolated in `services/gemini_client.py` for an easy switch.
- AI figures are checked against the supplied data (numbers the model invents are dropped), but wording is still model-written, hence the "AI" label.
- Reminders cover the "paid order waiting for the restaurant to accept" case (`REMINDER_RULES` makes other statuses a one-line addition).
- Notifications are in-app and polled every 20–30 s; no e-mail/SMS/push, no WebSockets.
- Access tokens are kept in `localStorage` (mitigated by a strict CSP and output escaping; an HttpOnly cookie plus CSRF protection would be stronger). Logout discards the token client-side; there is no server-side revocation list.
- No password reset or e-mail verification flow.
- Delivery partners have no live location or availability toggle.
- Schema migrations are not automated (see Production notes).
