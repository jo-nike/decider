# G45 `rate_limit`: which requests does a rate limiter let through?

Domain `ops_security`, category `G45_rate_limit`, default 250 cases (125 worlds, fair then
stress). Generator `src/s1bench/gens/g45_rate_limit.py`, version 1.

One client sends 8-16 requests; a limiter allows or rejects each. The questions: is a numbered
request allowed, and how many requests are rejected in total.

## World schema

| Field | Type | Meaning |
|---|---|---|
| `client`, `api` | str | *render only* |
| `origin_clock` | int | *render only*: the clock time of second 0, in seconds after midnight |
| `policy` | object | `{kind: "fixed_window", limit, window}`, `{kind: "sliding_window", limit, window}` or `{kind: "token_bucket", capacity, refill_every}` |
| `requests` | list of ints | request times in whole seconds after second 0, non-decreasing; request numbers are 1-based positions. Several requests may share a second; they are handled in list order |
| `ask` | list | `["ok"]`, `["rejected"]` or `["ok", "rejected"]` |
| `probe` | int or null | when `ok` is asked: a 1-based request number |
| `rejected_options` | object or null | when `rejected` is asked: option id -> count (int) |

## Gold rules

Process the requests in order. A rejected request never counts against a limit and never uses a
token.

- **fixed_window** (`limit` N, `window` W): the window of a request at second `t` is
  `floor(t / W)`. The request is allowed iff fewer than N earlier requests **in the same window**
  were allowed.
- **sliding_window** (N, W): a request at second `t` is allowed iff fewer than N earlier requests
  that were allowed have a time `t'` with `t' > t - W` (an allowed request exactly W seconds
  earlier no longer counts; one at the same second does).
- **token_bucket** (`capacity` C, `refill_every` r): the bucket holds C tokens at second 0. One
  token is added at every positive multiple of r seconds (r, 2r, 3r, ...), and the bucket never
  holds more than C. A token added at the same second as a request is added before the request
  is handled. A request is allowed iff the bucket holds at least one token; an allowed request
  removes one token.

- `ok` (noul): `true` iff request number `probe` is allowed.
- `rejected` (choice): the option id whose value is the total number of rejected requests.

## Renderings

Both regimes state the policy in full. **fair** gives each request's time in seconds and a
precomputed helper column (its window for fixed windows, `t - W` for sliding windows, tokens
added since the previous request for token buckets). **stress** gives clock times
(`HH:MM:SS`) and the clock time of second 0.

## Traps

`policy_confused` (fixed and sliding windows exchanged; a token bucket that never refills),
`rejected_requests_counted` (rejected requests count against the limit or use a token),
`edge_inclusive` (a request exactly on a window or refill boundary is put on the earlier side).
