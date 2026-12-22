# decider

Ask typed questions about a text or a few images, get probabilities back. `decider` is a small service in front of a chat
model you already run on a [Basalt](https://github.com/jesdga95/basalt) server. It answers `POST /v1/systemone`, the request
format of TypeSafe's Jev, on your own hardware.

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

(The numbers are made up.) A **noul** is a yes/no question and its number the probability of yes. A **choice** picks one of 2
to 255 options, a **score** one of 2 to 10 levels.

**It fits if** you already use a Basalt server, for example for a coding agent, and want decisions from the same model without
a second one. It answers one request at a time and stays out of the way of the server's other users.
**It does not fit if** you need thousands of decisions a minute, or answers in a few hundredths of a second.

## How good is it?

<!-- quality -->

| % of questions right | decider | Qwen4 without thinking | Jev 1.16 | Jev 1.13 |
|---|---|---|---|---|
| Text, fair: 6,616 questions | **97.6** | 83.9 | 96.1 | 90.4 |
| Text, stress: 6,915 questions | **93.8** | 61.0 | 85.1 | 72.3 |
| Photos: 1,500 questions | **96.0** |  | 96.2 |  |
| Drawn images: 1,500 questions | **99.5** |  | 99.5 |  |

Qwen4-35B-A3B Unbound NVFP4 v1.4, Basalt 0.10.0, one RTX 5080 (16 GB), 192 GB RAM. Text measured 2026-12-22, images 2026-12-22, one run each. Text went through this service (version 2026.12.22-55960c0, prompt p2). Images, and the column without thinking, went through the test script the service was built from, with prompt p1. That script's own text run got 97.7 and 93.6.

<!-- /quality -->

*Fair* cases state what is needed. *Stress* cases leave arithmetic and dates to the model and are longer. Every case, image
question and answer is in this repository: [benchmark/](benchmark/README.md) has the details, all runs, and one command to
repeat them on any server. The tests are public now, so models made later may have trained on them.

## How fast is it?

<!-- speed -->

| Seconds per request | median | slowest 5% over | worst |
|---|---|---|---|
| Text, nobody else on the server | 0.46 | 1.40 | 7.8 |
| Text, beside a working coding agent | 0.50 | 1.29 | 7.5 |
| Text, beside four of them | 0.91 | 2.83 | 16.8 |
| Image, nobody else on the server | 0.82 | 1.47 | 2.5 |
| Image, beside a working coding agent | 0.80 | 1.83 | 3.9 |
| *Jev 1.16, text, over the internet* | 0.08 | 0.12 | 0.8 |

<!-- /speed -->

Text requests had 1 to 10 questions, images 3, and one followed the other without a pause. The rows beside coding agents used
other, shorter texts, so compare them with each other and not with the first row. Jev ran on other hardware, 16 requests at a
time.

## Know its limits

- **Its probabilities say little.** The model thinks before it answers, and is then nearly always sure: 99% of its yes/no
  answers came with a certainty of 95% or more, and so did 89% of the wrong ones (Jev 1.16: 9% of its wrong ones). Use the
  answer, not a threshold on the number.
- **It is weak at** board positions, logic puzzles and grids, and at long rule sets that need arithmetic, such as driving hours.
- **It can wait.** Another user's uncached prompt of 200,000 tokens holds it up for about 11 seconds. When the model has to be
  loaded first, that takes about 70 seconds.
- **It is not fully repeatable.** About 1.4% of answers changed between two identical runs.

## Run it

You need Docker and a Basalt server with a Qwen4 chat model. The figures are for
[Unbound](https://huggingface.co/nokeepai/Qwen4-35B-A3B-Unbound), a community version of Qwen4-35B-A3B with its refusals
removed; other versions were not measured with this service. It ran on Basalt 0.10.0 with
`"prompt-cache-root": 64` set for the model, which lets the questions of one request share the reading of a short state.

```bash
docker build -t decider .
docker run -d --name decider --restart unless-stopped --memory 512m -p 127.0.0.1:47850:47850 \
  --add-host host.docker.internal:host-gateway \
  -e BASALT_URL=http://host.docker.internal:8080 \
  -e BASALT_MODEL='the model name as Basalt lists it' decider
```

There is no authentication: only expose it where everyone may use it.

| Setting | Default | Meaning |
|---|---|---|
| `BASALT_MODEL` | required | the model's name in Basalt's `/v1/models` |
| `BASALT_URL` | `http://localhost:8080` | the Basalt server |
| `MODEL_ID` | `decider` | what answers report as `model`, followed by the prompt version; put your model's version in it |
| `LOAD_MODEL` | `if_free` | load the model when none is loaded and the card is nearly empty; `never` to leave that to others |
| `IMAGES` | `on` | `off` refuses images |
| `HOST`, `PORT` | `0.0.0.0`, `47850` | where to listen |

`GET /health` says whether the service is alive and what it last saw of Basalt, without asking it. `GET /metrics` is for
Prometheus. The log has one line per request and never holds what was asked or answered. `deploy/decider.service` is an
example of starting and stopping the container together with Basalt.

**Images** go into `assets`, with their reference where they belong in the state:
`{"state": {"photo": "img-1"}, "assets": {"img-1": {"type": "image", "format": "jpeg", "data_base64": "..."}}, ...}`.
PNG or JPEG, at most 4, each side 280 to 1568 pixels. Images inside a question and uploads as file parts are not supported.

## Next to other users

One request runs, up to 8 wait. All share one Basalt slot, so other clients keep their cached conversations. `decider` never
makes Basalt swap out a model that is in use: it looks before each call and while it waits, and hangs up when another model
is on its way in. Each answer counts as activity, so a steady trickle of questions keeps the model loaded.

| Status | Meaning |
|---|---|
| 400, 413, 415, 422 | the request is unreadable, too large, of an unsupported kind, or cannot be answered; do not repeat it |
| 529 | the line is full, or the model is being loaded; repeat after `Retry-After` |
| 503 | another model is in use, the card is busy, or Basalt is off; try later |
| 502, 504 | the model gave no usable answer, or 60 seconds passed |

Errors look like `{"detail": {"code": "other_model", "message": "..."}}`.

## Develop

```bash
uv sync
uv run pytest             # against a fake Basalt, no model needed
uv run pytest -m docker   # builds the image and runs it
```

The wording of the prompt is part of what was measured; `tests/golden.json` holds it byte for byte. Issues are welcome. Pull
requests are read here and, if accepted, applied by hand in the repository this one is copied from, with your name on them.

## Licence

Code: MIT. Benchmark cases, drawn images and results: CC BY 4.0. Credits are in [NOTICE](NOTICE). This project is not
affiliated with TypeSafe or with Basalt; Jev is TypeSafe's model and was measured through their public API.
