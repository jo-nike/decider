# decider

Ask typed questions about a text or a few images and get probabilities back. `decider` puts a small
`POST /v1/systemone` in front of a chat model that a [Basalt](https://github.com/jesdga95/basalt) server
already runs, and is careful not to get in the way of whoever else uses that server.

> **Early version.** The service has only been run against a stand-in for Basalt so far. Quality and speed
> figures, and the benchmark behind them, will follow here.

## An example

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

The answer has this shape (the numbers are made up):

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

- **noul** is a yes/no question; the number is the probability of yes. `criteria` may describe `true` and `false`.
- **choice** picks one of 2 to 255 options. **score** picks one of 2 to 10 levels and gives the expected level.
- **Images:** list them in `assets` and write their reference where they belong in the state:
  `{"state": {"photo": "img-1"}, "assets": {"img-1": {"type": "image", "format": "jpeg", "data_base64": "..."}}, ...}`.
  PNG or JPEG, at most 4, each side 280 to 1568 pixels. Not supported: images inside a question, and uploads as file
  parts.

## Run it

You need a Basalt server with a Qwen4 chat model; the prompt was developed on Qwen4-35B-A3B with Basalt 0.10.0.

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

`GET /health` says whether the service is alive and what it last saw of Basalt. It never asks Basalt anything.
`GET /metrics` is for Prometheus. The log has one line per request and never holds what was asked or answered.

`deploy/decider.service` is an example of starting and stopping the container together with Basalt.

## How it behaves next to other users

- One request runs at a time and up to 8 wait. All of them share one Basalt slot, so the cached conversations of
  other clients stay where they are.
- It never makes Basalt swap out a model that is in use. It looks before each call and while it waits, and hangs up
  when another model is on its way in.
- Every answer it gives counts as activity for Basalt, so a steady trickle of questions keeps the model loaded.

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

The wording of the prompt is part of what was measured. `tests/golden.json` holds it byte for byte.

## Licence

MIT. This project is not affiliated with TypeSafe, whose System One request format it follows, or with Basalt.
