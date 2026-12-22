# decider

Ask typed questions about a text or a few images, get probabilities back. `decider` is a small service in front of a chat
model you already run on a [Basalt](https://github.com/jesdga95/basalt) server. It answers `POST /v1/systemone` on your own
hardware, in a subset of the [format of TypeSafe's Jev](https://docs.typesafe.ai/api/system-one).

```bash
curl -s http://localhost:47850/v1/systemone -H 'Content-Type: application/json' -d '{
  "state": {"order": 118, "status": "lost in transit", "days_late": 9},
  "questions": {
    "refund": {"type": "noul", "instructions": "Should this order be refunded?"},
    "team": {"type": "choice", "instructions": "Who handles this?",
             "criteria": {"shipping": "lost or late parcels", "billing": "payment problems"}},
    "urgency": {"type": "score", "instructions": "How urgent is it?", "criteria": ["can wait", "this week", "today"]}
  }
}'
```

```json
{"model": "decider-p2",
 "answers": {
   "refund": {"type": "noul", "noul": 0.93},
   "team": {"type": "choice", "choice": "shipping", "confidence": 0.98,
            "probabilities": {"shipping": 0.98, "billing": 0.02}},
   "urgency": {"type": "score", "score": 1.62, "confidence": 0.64,
               "legend": {"0": "can wait", "1": "this week", "2": "today"},
               "probabilities": {"0": 0.02, "1": 0.34, "2": 0.64}}},
 "usage": {"input_tokens": 612, "output_tokens": 88}}
```

(The numbers are made up; real ones are nearly always close to 0 or 1.) A **noul** is a yes/no question and its number the
probability of yes. A **choice** picks one of 2 to 255 options, a **score** one of 2 to 10 levels.

**Not supported** from TypeSafe's format: `box` questions, instructions that are missing or not plain text, images inside a
question or as file parts, a choice or score with a single option, more than 64 questions, and `GET /v1/models`. Leave `model`
out or send `decider-latest`; TypeSafe's model names are refused.

**It fits if** you already use a Basalt server, for example for a coding agent, and want decisions from the same model without
a second one. It answers one request at a time and stays out of the way of the server's other users.
**It does not fit if** you need more than about 100 requests a minute, or answers in a few hundredths of a second.

## How good is it?

`decider` here is Qwen4 *with* thinking: it reasons briefly before each answer.

<!-- quality -->

| % of questions right | decider | Qwen4 without thinking | Jev 1.16 | Jev 1.13 |
|---|---|---|---|---|
| Text, fair: 6,616 questions | **97.6** | 83.9 | 96.1 | 90.4 |
| Text, stress: 6,915 questions | **93.8** | 61.0 | 85.1 | 72.3 |
| Photos: 1,500 questions | **96.0** | not run | 96.2 | not run |
| Drawn images: 1,500 questions | **99.5** | not run | 99.5 | not run |

Qwen4-35B-A3B Unbound NVFP4 v1.4, Basalt 0.10.0, one RTX 5080 (16 GB), 192 GB RAM. Text measured 2026-12-22, images 2026-12-22, one run each. Text went through this service (version 2026.12.22-55960c0, prompt p2). Images, and the column without thinking, went through the test script the service was built from, with prompt p1. That script's own text run got 97.7 and 93.6.

<!-- /quality -->

*Fair* cases state what is needed. *Stress* cases leave arithmetic and dates to the model, and a few are much longer. Every
case, image question and answer is in this repository: [benchmark/](benchmark/README.md) has the details, all runs, what to
know before comparing, and one command to repeat them on any server. The test script is not included. The tests are public
now, so models made later may have trained on them. TypeSafe calls Jev's image support
[not yet ready for production](https://docs.typesafe.ai/images).

## How fast is it?

<!-- speed -->

| Seconds per request | through | median | slowest 5% over | worst |
|---|---|---|---|---|
| Text, nobody else on the server | this service | 0.46 | 1.40 | 7.8 |
| Text, beside a working coding agent | this service | 0.50 | 1.29 | 7.5 |
| Text, beside four of them | test script | 0.91 | 2.83 | 16.8 |
| Image, nobody else on the server | test script | 0.82 | 1.47 | 2.5 |
| Image, beside a working coding agent | this service | 0.80 | 1.83 | 3.9 |
| *Jev 1.16, text* | the internet | 0.08 | 0.12 | 0.8 |
| *Jev 1.16, image* | the internet | 0.09 | 0.15 | 0.3 |

<!-- /speed -->

Text requests had 1 to 16 questions, half of them just one; images had 3. One followed the other without a pause. The rows
beside coding agents used other cases, which are private, and prompt p1, so compare them with each other and not with the
first row. Jev ran on other hardware, 16 text requests or one image at a time.

## Know its limits

- **Its probabilities say little.** The model thinks before it answers, and is then nearly always sure: 99% of its yes/no
  answers came with a certainty of 95% or more, and so did 89% of the wrong ones (Jev 1.16: 9% of its wrong ones). Use the
  answer, not a threshold on the number.
- **It is weak at** board positions, logic puzzles and grids, and at long rule sets that need arithmetic, such as driving hours.
- **It can wait.** Another user's uncached prompt of 200,000 tokens holds it up for about 11 seconds. When the model has to be
  loaded first, that takes about 70 seconds.
- **It is not fully repeatable.** Between two identical runs of the test script 52 of 3,605 answers changed, 1.4%.

The figures in the last two points were measured privately; their data is not here.

## Run it

You need Docker and a Basalt server with a Qwen4 chat model. The figures are for
[Unbound](https://huggingface.co/nokeepai/Qwen4-35B-A3B-Unbound), a community version of Qwen4-35B-A3B with its refusals
removed; other versions were not measured with this service. It ran on Basalt 0.10.0 with
`"prompt-cache-root": 64` set for the model, which lets the questions of one request share the reading of a short state.

Basalt listens on 127.0.0.1 by default. On Linux, a container on the same machine reaches that with `--network host`:

```bash
docker build -t decider .
docker run -d --name decider --restart unless-stopped --memory 512m --network host -e HOST=127.0.0.1 \
  -e BASALT_MODEL='the model name as Basalt lists it' decider
```

Anywhere else, Basalt has to listen on an address the container can reach, with `--host 0.0.0.0`. Its documentation says
never to do that without an API key, so start it with `--api-key-file FILE` too. Replace `--network host -e HOST=127.0.0.1`
by `-p 127.0.0.1:47850:47850 -e BASALT_URL=http://ADDRESS:8080 -e BASALT_API_KEY="$(head -n 1 FILE)"`.

`decider` itself has no authentication: only expose it where everyone may use it.

| Setting | Default | Meaning |
|---|---|---|
| `BASALT_MODEL` | required | the model's name in Basalt's `/v1/models` |
| `BASALT_URL` | `http://localhost:8080` | the Basalt server |
| `BASALT_API_KEY` | none | the key Basalt was started with, if any; never logged or shown |
| `MODEL_ID` | `decider` | what answers report as `model`, followed by the prompt version; put your model's version in it |
| `LOAD_MODEL` | `if_free` | load the model when none is loaded and the card is nearly empty; `never` to leave that to others |
| `IMAGES` | `on` | `off` refuses images |
| `HOST`, `PORT` | `0.0.0.0`, `47850` | where to listen |

`GET /health` says whether the service is alive and what it last saw of Basalt, without asking it. `GET /metrics` is for
Prometheus. The log has one line per request and never holds what was asked or answered. `deploy/decider.service` is an
example of starting and stopping the container together with Basalt.

**Images** go into `assets`, with their reference where they belong in the state:
`{"state": {"photo": "img-1"}, "assets": {"img-1": {"type": "image", "format": "jpeg", "data_base64": "..."}}, ...}`.
PNG or JPEG, at most 4, each side 280 to 1568 pixels. A reference counts as a whole text value or as a word of its own inside
a text, never in a key, a number or a part of a word. A UUID is the safest choice.

## Next to other users

One request runs, up to 8 wait. All share one Basalt slot, so other clients keep their cached conversations. `decider` never
makes Basalt swap out a model that is in use: it looks before each call and while it waits, and hangs up when another model
is on its way in. Each answer counts as activity, so a steady trickle of questions keeps the model loaded.

| Status | Meaning |
|---|---|
| 400, 413, 415, 422 | the request is unreadable, too large, of an unsupported kind, or cannot be answered; do not repeat it |
| 529 | the line is full, or the model is being loaded; repeat after `Retry-After` |
| 503 | another model is in use, the card is busy, or Basalt is off; try later. `basalt_refused`: Basalt wants another API key or host name |
| 502, 504 | the model gave no usable answer, or 60 seconds passed |

Errors look like `{"detail": {"code": "other_model", "message": "..."}}`.

## Develop

```bash
uv sync
uv run pytest             # against a fake Basalt, no model needed; downloads gitleaks for one test file
uv run pytest -m docker   # builds the image and runs it
```

The wording of the prompt is part of what was measured; `tests/golden.json` holds it byte for byte. `scripts/publish.py` (leak
check before publishing), `tests/frozen.py` (comparison with the test script) and `.gitea/` (CI) are the maintainer's and
need things that are not here. Issues are welcome. Pull requests are read here and, if accepted, applied by
hand in the repository this one is copied from, with your name on them.

## Licence

Code: MIT. Benchmark cases, drawn images and results: CC BY 4.0. Credits are in [NOTICE](NOTICE). This project is not
affiliated with TypeSafe or with Basalt; Jev is TypeSafe's model and was measured through their public API.
