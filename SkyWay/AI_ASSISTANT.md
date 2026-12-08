# AI flight assistant (DeepSeek)

A chat page for customers: *Customer menu → AI assistant*. The customer writes a sentence such as
"明天上海到香港有没有空位？" or "Flights from Shanghai to Dubai under 5500, cheapest first", and the page shows the
matching real flights as ticket cards with a **Buy ticket** button.

## 1. Set it up

1. Create an API key on the DeepSeek platform (platform.deepseek.com) and top up a small amount.
2. Copy `.env.example` to `.env` and write your key after `DEEPSEEK_API_KEY=` (run `pip install -r requirements.txt` once so `python-dotenv` is installed). `.env` is listed in `.gitignore`, so it is not committed. Do not hand it in. Alternatively set an environment variable before starting the app:

   ```bash
   # Mac / Linux
   export DEEPSEEK_API_KEY="sk-xxxxxxxx"
   python app.py
   ```
   ```powershell
   # Windows PowerShell
   $env:DEEPSEEK_API_KEY="sk-xxxxxxxx"
   python app.py
   ```
3. Open the assistant page. The badge at the top right shows **DeepSeek** when a key is found and **Basic mode** when not.

No new Python package and no change to the SQL files are needed.
Optional settings (environment variables or `config.py`): `DEEPSEEK_MODEL` (default `deepseek-chat`),
`DEEPSEEK_BASE_URL`, `DEEPSEEK_TIMEOUT` (20 s), `AI_MAX_PER_HOUR` (30 questions per customer per hour).

## 2. How it works

```
customer sentence ─► DeepSeek ─► JSON {source, destination, date, max_price, only_available, sort, ...}
                                      │  (the model never writes SQL and never sees the database)
                                      ▼
                     Python checks every value against the real airports / airlines
                                      ▼
                     search_upcoming_flights()  (the same parameterised query as the normal search)
                                      ▼
                     flight cards rendered by our own template  (prices and seats come from the database)
```

- The sentence above the cards ("Found 3 flights ...") is written by our code from the real result, so the model cannot
  invent flights, prices or seats.
- A follow-up such as "后天呢" or "只要最便宜的" keeps the previous search and changes only what was mentioned.
- **Basic mode** (no key, no network, timeout or an unusable answer): a small rule-based parser understands airport
  codes, English and Chinese city names, dates (今天 / 明天 / 后天 / 12月18日 / 2026-12-18), "空位 / seats", "最便宜 /
  cheapest", "3000 元以内 / under 3000" and "flight 999". So the demo never breaks when the network does.

## 3. Security notes (for the report)

| Risk | What is done |
|---|---|
| Model output used in SQL (SQL injection, prompt injection) | The model only returns parameters. Place names must match an airport code or city in the database, the airline must be in the airline table, numbers are converted with `int()` / `float()` and range-checked, dates are parsed. Then the normal **prepared statement** runs. A reply such as `Shanghai'; drop table flight;--` is rejected because it is not a known place (tested). |
| Model text shown on the page | Written with `textContent`, so it can never run as HTML. Only the flight cards (our own template, auto-escaped) are inserted as HTML. |
| Privileges | Only logged-in customers can open the page or call `/customer/assistant/ask` (`role_required`). The database session still runs as `role_customer`, so the assistant cannot read or change more than a customer can. |
| Cross-site requests | The endpoint accepts only JSON requests (a plain HTML form from another site is rejected with 400). |
| API cost / abuse | Message length limited to 300 characters, 30 questions per customer per hour. |
| Secrets | The API key is read from an environment variable and never stored in the code or the database. |
| Privacy | Only the customer's sentence, today's date, the airport list and the airline list are sent to DeepSeek. No names, emails, tickets or purchase data are sent. |

Limitations: the model needs internet access and costs a little per question; the rate limit is kept in memory
(per process); the assistant searches and shows flights, buying still needs a click on the **Buy ticket** button.

## 4. Files

New files:

| File | What is in it |
|---|---|
| `ai_chat.py` | Blueprint `/customer/assistant` (page, `/ask`, `/reset`), DeepSeek call, rule-based fallback, parameter checks, search, answer text. |
| `templates/customer/assistant.html` | The chat page. |
| `templates/customer/_chat_flights.html` | Renders the flight cards inside the chat (uses the same `flight_card` macro as the search page). |
| `static/js/chat.js` | Sends the sentence, shows the typing dots, answer and cards; keeps the conversation while the browser tab is open. |
| `static/css/chat.css` | Chat bubbles, typing animation, suggestion chips. |

Changed files (compared with the previous version of the project):

| File | Change |
|---|---|
| `app.py` | `from ai_chat import bp as assistant_bp` and `app.register_blueprint(assistant_bp)` |
| `config.py` | DeepSeek settings added at the end |
| `templates/dash.html` | "AI assistant" link in the customer menu |
| `templates/icons.html` | two new icons: `sparkle`, `send` |
| `README.md`, `docs/file_list.md` | mention the assistant |
