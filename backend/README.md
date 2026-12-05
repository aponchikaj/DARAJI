# დარაჯი — backend

Python 3.11+, FastAPI, uv, Postgres (Supabase). AI აგენტი აქციაზე ყიდულობს, თანხას TBC-ზე ბლოკავს და
მაღაზიას მხოლოდ მაშინ გადასცემს, როცა ჩაბარებული ნივთი ფოტოშემოწმებას გაივლის.

## Setup & Run

```bash
cd backend
uv sync                                  # Python-ის გარემო და დამოკიდებულებები
cp .env.example .env                     # ჩაწერე DATABASE_URL, LLM_API_KEY და FRONTEND_URL
./run.sh                                 # 8200 TBC-ემულატორი, 8101/8102 მაღაზიები, 8000 orchestrator
```

ბაზა: Supabase-ის Connection string (URI) `?sslmode=require`-ით, ან ლოკალური Postgres:

```bash
docker run -d --name daraji-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=daraji -p 5432:5432 postgres:16
```

ცხრილები პირველ გაშვებაზე თავად იქმნება. API და Swagger: http://localhost:8000/docs

## შემოწმება

| ბრძანება | რას ამოწმებს | რა სჭირდება |
| --- | --- | --- |
| `uv run pytest` | 124 ტესტი: T1–T12, P1–P10, settlement, audit, ბაზა, კონფიგი, ფილტრი | Postgres (`TEST_DATABASE_URL`) |
| `./smoke.sh` | მთელი ჯაჭვი რეალურ პროცესებზე, LLM-ის გარეშე; ცალკე schema, ბოლოს იშლება | Postgres |
| `uv run python -m scripts.check_tbc --auto` | TBC-ის ჩეკლისტი ემულატორზე | `./run.sh` |
| `uv run python -m scripts.check_tbc` | იგივე ჩეკლისტი sandbox-ზე: approval_url-ს ბეჭდავს | sandbox-ის გასაღებები `.env`-ში |
| `uv run python -m scripts.check_llm` | tool calling, vision ვერდიქტი, injection-ის კლასიფიკატორი | `LLM_API_KEY` |

Postgres-ის გარეშე ბაზაზე დამოკიდებული ტესტები გამოტოვდება (`s`), დანარჩენი მაინც ეშვება.

## როგორ წყვეტს ამოცანას AI

LLM-ს ფულზე წვდომა არ აქვს. Shopper ქართულ მოთხოვნას მანდატად აქცევს, ეძებს, ადარებს და ითხოვს
`request_purchase(checkout_id)`-ს. Inspector ფოტოს აღწერს მკაცრი JSON-ით. ყველა ფულის გადაწყვეტილებას
იღებს Policy engine (ჩვეულებრივი კოდი, `policy/`), და მხოლოდ ის იძახებს TBC-ის ადაპტერს.

## რეალური vs mock

| კომპონენტი | სტატუსი | განმარტება |
| --- | --- | --- |
| LLM-ის tool calling, ქართული დიალოგი | რეალური | Claude, `agent/shopper.py` |
| MCP პროტოკოლი | რეალური | Streamable HTTP, ორი სერვერი |
| Policy engine, audit log | რეალური | P1–P10, SHA-256 ჯაჭვი Postgres-ში, append-only trigger |
| Vision ინსპექცია | რეალური | Claude vision, `agent/inspector.py` |
| ბაზა | რეალური | Postgres / Supabase |
| TBC Checkout | sandbox ან ემულატორი | ერთი ადაპტერი, `TBC_BASE_URL` წყვეტს |
| AP2 მანდატები | იმიტაცია | JWT ES256, SD-JWT-ისა და Credential Provider-ის გარეშე |
| მაღაზიები, კატალოგები, მიწოდება | mock | JSON ფაილები, სტატუსი დემოს ღილაკით |
| ფასების ისტორია, ქეშბექის პირობები | mock | სტატიკური JSON |
| მომხმარებლის ავტორიზაცია | არ არის | ერთი სადემონსტრაციო მომხმარებელი |

## Error scenarios

| სცენარი | ქცევა | ტესტი |
| --- | --- | --- |
| დაჯავშნა ვერ მოხერხდა (ცრუ მარაგი) | აგენტი იმავე მანდატით მეორე მაღაზიას ცდის | T3 |
| injection მაღაზიის ტექსტში | P8 → DENY, მაღაზია სესიაში იბლოკება | T4 |
| ყალბი ფასდაკლება | P6 → NEEDS_APPROVAL, ჩანს რეალური % | `test_fake_discount_needs_approval` |
| ბარათი უარყოფილია / ვადა გავიდა | PAYMENT_FAILED, resultCode, დაჯავშნა უქმდება | T5, `test_expired_payment_via_poll` |
| callback არ მოვიდა | polling ყოველ 5 წამში | `test_expired_payment_via_poll` |
| callback ორჯერ მოვიდა | მდგომარეობა ერთხელ იცვლება, log-ში ორი ჩანაწერი | T10 |
| completion/cancel 4xx/5xx | მდგომარეობა არ იცვლება, audit + warning კონსოლში | `test_tbc_error_keeps_state_and_warns` |
| Inspector-მა არავალიდური JSON დააბრუნა | ერთი გამეორება, მერე HUMAN_REVIEW | `test_invalid_verdict_twice_goes_to_human` |
| იგივე ფოტო სხვა შეკვეთაზე / განმეორებითი საჩივარი | თაღლითობის სიგნალი → HUMAN_REVIEW | T9, `test_complaints.py` |
| LLM-ის გასაღები არ არის | `/api/chat` აბრუნებს გასაგებ შეცდომას, სერვერი არ ვარდება | `test_llm_errors.py` |
| სერვერის გადატვირთვა | შეკვეთები და audit ბაზაში რჩება | `test_data_survives_restart` |

## Trade-off-ები და მასშტაბირება

- Policy engine კოდია და არა LLM: დეტერმინისტულია, მაგრამ ყოველი ახალი სცენარი ახალ წესს ითხოვს.
- preAuth escrow-ის ნაცვლად: ბანკის არსებული მექანიზმია; ბლოკი 7 დღით შეზღუდულია (Visa).
- audit-ის ჯაჭვი `pg_advisory_xact_lock`-ით იწერება ერთ რიგში: რამდენიმე პროცესიც უსაფრთხოა, მაგრამ
  ჩაწერა სერიულია. დიდ მასშტაბზე: ცალკე audit სერვისი ან Merkle-ის ბლოკები.
- orchestrator ერთი პროცესია (asyncio lock). რამდენიმე ინსტანსზე: optimistic locking შეკვეთის ვერსიით,
  callback-ების რიგი payId-ის idempotency გასაღებით.

## API (პორტი 8000)

| მეთოდი | გზა | რას აკეთებს |
| --- | --- | --- |
| POST | `/api/chat` `{session_id, message}` | Shopper. აბრუნებს `reply`, `events` (`mandate_draft`, `out_of_stock`, `decision`, `loop_limit`) |
| GET | `/api/chat/{session_id}/steps?since=N` | აგენტის ნაბიჯები ცოცხლად (`label_ka`, `status`: running/done/error, `busy`). ფრონტი POST /api/chat-ის პარალელურად წამში ერთხელ კითხულობს |
| GET | `/api/products/compare?query=&max_price=` | ორივე მაღაზია: ფასი, `claimed_discount_pct`, `real_discount_pct`, `discount_honest`. LLM არ სჭირდება |
| POST | `/api/mandates/{id}/confirm` `{terms?}` | მომხმარებელი ხელს აწერს მანდატს |
| POST | `/api/mandates` | მანდატი აგენტის გარეშე (სარეზერვო) |
| POST | `/api/purchase` `{mandate_id, merchant_id, product_id}` | ყიდვა LLM-ის გარეშე (სარეზერვო დემო) |
| GET | `/api/orders`, `/api/orders/{id}` | შეკვეთები: `state`, `decision`, `approval_url`, `tbc_status`, `pending_offer`, `warning` |
| POST | `/api/orders/{id}/approve`, `/deny` | ლიმიტს ზემოთ ყიდვის დადასტურება |
| POST | `/api/orders/{id}/confirm-ok` | „ყველაფერი რიგზეა" → სრული ჩამოჭრა |
| POST | `/api/orders/{id}/photos` multipart `files[]`, `complaint` | ფოტო → Inspector → Policy |
| POST | `/api/orders/{id}/offer` `{accept}` | მცირე ხარვეზზე ფასდაკლების თანხმობა |
| POST | `/api/orders/{id}/human` `{action, amount?}` | ადამიანის კონსოლი: `capture_full`, `capture_partial`, `release` |
| GET | `/api/orders/{id}/bundle` | მტკიცებულებების პაკეტი + `verify_bundle` |
| GET | `/api/audit?order_id=` | audit log + `chain_ok` |
| POST | `/api/demo/reset` | დემო თავიდან: ახალი schema, მაღაზიების მარაგი აღდგება. ძველი შეკვეთები და audit არ იშლება; ახალი ჯაჭვი ძველის ბოლო ჰეშს ებმის. გამორთვა: `DEMO_RESET_ENABLED=false` |
| POST | `/api/demo/orders/{id}/deliver` `{damaged}` | დემოს ღილაკი: ჩაბარება |
| POST | `/api/demo/orders/{id}/fast-forward` `{timer}` | `auto_capture` (24 სთ) ან `hold_expiry` (7 დღე) |
| POST | `/payments/tbc/callback` | TBC callback; სტატუსს GET-ით ვკითხულობთ |
| GET | `/ui/return?order=` | TBC-დან დაბრუნება: სტატუსს ამოწმებს და გადაამისამართებს `FRONTEND_URL/?order=...`-ზე |

ფრონტი (Vite) ყველაფერს `/api`-ით იძახებს proxy-ით `:8000`-ზე, ამიტომ CORS საჭირო არ არის.
`/api/chat`-ის `events`: `mandate_draft`, `comparison` (იგივე ველები, რაც `/api/products/compare`), `out_of_stock`,
`decision` (`order_id`, `outcome`, `failed_rules`, `reasons_ka`, `approval_url`), `loop_limit`.
