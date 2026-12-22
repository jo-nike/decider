# The benchmark

Two tests for any server that answers `POST /v1/systemone`: 10,028 text cases (`fresh10k`) and 1,000 images.
Everything needed to repeat them is here, together with the answers behind every published figure.

```bash
cd benchmark
uv run bench fresh10k --url http://localhost:47850/v1/systemone --model decider-latest
uv run bench images   --url http://localhost:47850/v1/systemone --model decider-latest
```

Each command sends everything, one request at a time, and prints the scores. `--limit 200` gives a quick try,
`--at-once 8` sends more at a time, `--key-env NAME` takes an API key from an environment variable. A run that
stopped goes on when the same command is given again.

`uv run bench verify` needs no server: it works out every published total again from the published answers.

## Please read this before comparing

- **These tests are public now.** Models made after publication may have trained on them. To compare models over time,
  make a set with a new seed, run all of them on it, and publish that set with the results:
  `uv run --extra generate bench generate --seed 12345` for text, `uv run --extra draw python -m bench.draw new --seed 12345`
  for images.
- **"New" families were new only until publication.** Families G28 to G47 were written for this test. Before the runs
  published here no model had seen them; the Jev runs then sent them to TypeSafe's servers, Jev 1.16 first.
- **The older families, G01 to G27, are not neutral.** Earlier versions of them had been tried on Jev 1.13 and Clef, and
  four were changed after those scores were known: `needle`, `negation` and `gsm_isomorph` were made harder, and `cutoff`
  no longer states the answer in its fair cases. Jev had scored 100% on the fair cases of `needle`, `negation` and `cutoff`.
  The prompt of `decider` was tuned on other cases of older families. The scores are therefore also given apart, below.
- **COCO's photos are widely used,** so they may have been in any model's training data all along. The drawn images
  cannot have been, before publication.
- **`gsm_isomorph` measures less than it seems.** Its wrong options are computed from the right one (one more, twice as
  much, and so on), so a rule that looks only at the options and never at the problem finds the answer 96 to 99% of the
  time. It is 169 cases, all in the stress part. They stay in, because the test was run with them.
- **Expected answers can be wrong.** Those of the text cases and the drawings are computed. Those of the photos come from
  COCO's labels, which miss things: of the 60 photo questions Qwen4 got wrong, Jev 1.16 got 39 wrong as well.

## Text: `fresh10k`

Every case is made by code: 47 families, from delivery cut-offs and access rules to grid puzzles and vote counts. A family
draws a small world, computes the expected answers from it, and writes it out as text or JSON. The answers never come from
the written text. For each family, `specs/families/` describes the rules and `tests/gens/solver_*.py` solves them a second
time, written from the description alone.

- **Fair** cases state what is needed. **Stress** cases leave arithmetic and dates to the model and have up to 250 options.
  A typical one is no longer than a fair case, but a few are much longer. Most worlds come in both forms.
- About a quarter of the cases are the **dev** part, for tuning. Scores are for the other three quarters, the **test** part.
  A case and its variants are always in the same part.

% of questions right, test part. "Whole cases" are those with every question right.

<!-- text -->

| Fair, 3,707 cases | all 6,616 | yes/no 3,644 | choice 2,694 | score 278 | whole cases |
|---|---|---|---|---|---|
| Qwen4 through this service | 97.6 | 98.5 | 96.4 | 98.9 | 96.0 |
| Qwen4, test script | 97.7 | 98.2 | 96.7 | 98.9 | 96.0 |
| Qwen4, test script, reasoning and answer in two calls | 97.4 | 98.2 | 96.0 | 99.6 | 95.6 |
| Qwen4, test script, without thinking | 83.9 | 88.8 | 76.2 | 93.2 | 75.5 |
| Jev 1.16 | 96.1 | 97.2 | 94.2 | 98.9 | 93.6 |
| Jev 1.13 | 90.4 | 92.8 | 86.5 | 96.4 | 84.8 |

| Stress, 3,845 cases | all 6,915 | yes/no 3,817 | choice 2,820 | score 278 | whole cases |
|---|---|---|---|---|---|
| Qwen4 through this service | 93.8 | 96.6 | 90.1 | 92.1 | 89.7 |
| Qwen4, test script | 93.6 | 96.2 | 90.2 | 91.7 | 89.5 |
| Qwen4, test script, reasoning and answer in two calls | 93.7 | 96.7 | 89.9 | 91.7 | 89.7 |
| Qwen4, test script, without thinking | 61.0 | 69.5 | 52.2 | 33.8 | 46.1 |
| Jev 1.16 | 85.1 | 89.5 | 80.0 | 77.7 | 77.1 |
| Jev 1.13 | 72.3 | 78.4 | 66.1 | 52.5 | 60.8 |

| Run | date | through | at once | median s | 5% over | worst |
|---|---|---|---|---|---|---|
| Qwen4 through this service | 2026-12-22 | this service, prompt p2, version 2026.12.22-55960c0 | 1 | 0.46 | 1.40 | 7.8 |
| Qwen4, test script | 2026-12-21 | the test script the service was built from, prompt p1 | 1 | 0.49 | 1.51 | 8.9 |
| Qwen4, test script, reasoning and answer in two calls | 2026-12-21 | the test script the service was built from, prompt p1 | 1 | 0.84 | 2.17 | 9.2 |
| Qwen4, test script, without thinking | 2026-12-21 | the test script the service was built from, prompt p1 | 1 | 0.28 | 0.59 | 68.2 |
| Jev 1.16 | 2026-12-21 | their API over the internet | 16 | 0.08 | 0.12 | 0.8 |
| Jev 1.13 | 2026-12-21 | their API over the internet | 16 | 0.07 | 0.14 | 0.8 |

Every Qwen4 run: Qwen4-35B-A3B Unbound NVFP4 v1.4, Basalt 0.10.0, one RTX 5080 (16 GB), 192 GB RAM.

<!-- /text -->

The older families (G01 to G27) apart from the new ones (G28 to G47), % of questions right, test part:

<!-- old and new -->

|  | questions | Qwen4 through this service | Jev 1.16 |
|---|---|---|---|
| Fair, older families | 3,856 | 98.6 | 98.2 |
| Fair, new families | 2,760 | 96.3 | 93.0 |
| Stress, older families | 4,155 | 93.7 | 86.5 |
| Stress, new families | 2,760 | 93.8 | 83.2 |

<!-- /old and new -->

The families `decider` is worst at. Each rests on few questions, so read them as a hint.

<!-- weakest -->

| Weakest, fair | questions | Qwen4 through this service | Jev 1.16 |
|---|---|---|---|
| `board_state` | 150 | 82.0 | 74.7 |
| `logic` | 67 | 89.6 | 83.6 |
| `grid_nav` | 157 | 91.7 | 66.9 |
| `check_digit` | 123 | 91.9 | 94.3 |
| `rate_limit` | 138 | 92.8 | 66.7 |
| `vote_tally` | 151 | 94.0 | 89.4 |

| Weakest, stress | questions | Qwen4 through this service | Jev 1.16 |
|---|---|---|---|
| `hos_compliance` | 159 | 57.9 | 57.2 |
| `route_opt` | 146 | 72.6 | 56.8 |
| `league_table` | 129 | 74.4 | 69.8 |
| `network_reach` | 113 | 77.0 | 77.9 |
| `capacity` | 98 | 77.6 | 51.0 |
| `rate_limit` | 138 | 88.4 | 63.0 |

<!-- /weakest -->

Jev was asked over the internet, 16 text requests or one image at a time; its times say nothing about the same hardware.
Qwen4 answered one request at a time. The worst time without thinking includes loading the model.

A line in `cases/fresh10k/*.jsonl.gz` is one case: `request` is what is sent, `gold` the expected answers, `meta` and
`provenance` say what it is and how it was made.

## Images

1,000 images with three questions each: two yes/no and one choice of five. 500 are drawn by `src/bench/draw.py` (receipts,
status panels, bar charts, gauges, shapes to count) and are in `images/drawn`. 500 are photos from COCO val2017. TypeSafe calls
Jev's image support [not yet ready for production](https://docs.typesafe.ai/images); it has to be switched on per request.

% of questions right:

<!-- images -->

|  | questions | Qwen4, test script | Jev 1.16 |
|---|---|---|---|
| All | 3,000 | 97.7 | 97.8 |
| Photos | 1,500 | 96.0 | 96.2 |
| Drawn | 1,500 | 99.5 | 99.5 |
| drawn: bars | 303 | 100.0 | 100.0 |
| drawn: gauge | 303 | 100.0 | 100.0 |
| drawn: panel | 288 | 99.7 | 98.3 |
| drawn: receipt | 303 | 99.7 | 100.0 |
| drawn: shapes | 303 | 98.0 | 99.0 |
| *seconds, median* |  | 0.82 | 0.09 |
| *date* |  | 2026-12-22 | 2026-12-21 |

<!-- /images -->

**The photos are not in this repository**, because they are not ours to give away. `images/questions.jsonl` has each
photo's name, licence and Flickr link, and our questions. The first run fetches the photos from COCO (82 MB) and checks
them against their hashes. Each photo keeps its own licence; many do not allow commercial use or changes.

## Speed beside other work

Seconds per request while coding agents work on the same Basalt server, without a pause between requests unless noted.
These runs used private cases and a recorded agent session, so they cannot be repeated from here. All decisions shared one
slot of the server.

<!-- beside others -->

| What | beside | through | cases | median s | 5% over | worst |
|---|---|---|---|---|---|---|
| text | nothing | test script | 1,655 | 0.49 | 1.11 | 7.2 |
| text | one coding agent working on the same server, a decision every 5 s | test script | 107 | 0.61 | 1.29 | 2.0 |
| text | one coding agent working on the same server | test script | 1,655 | 0.55 | 1.32 | 8.2 |
| text | one coding agent working on the same server | this service, prompt p1 | 1,655 | 0.50 | 1.29 | 7.5 |
| text | four coding agents working on the same server | test script | 1,655 | 0.91 | 2.83 | 16.8 |
| images | one coding agent working on the same server | this service, prompt p1 | 300 | 0.80 | 1.83 | 3.9 |

<!-- /beside others -->

## Grading

`src/bench/score.py` is short and has no dependencies. Yes means a probability of 0.5 or more. A choice is the most probable
option, a score the most probable level. Broken or missing answers are wrong.

## How far the published runs go

`../results` has one file of totals per run and the answers next to it. A version of a model, prompt and server is run once
on the test part, and the run is published however it comes out. Tuning used other cases, which are private. Dates are in UTC. `uv run bench tables` writes the
tables on this page and in the main README from those files.

Comments in `src/s1bench` and in the specs sometimes mention files that are not here. They belong to a larger private
benchmark from which this part is copied. Please report mistakes as issues.

## Licence and credits

The code is MIT, like the rest of the repository. Cases, questions, drawn images and answers are
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See `NOTICE` in the main folder for COCO, GSM8K, Decision Index
and Clef.
