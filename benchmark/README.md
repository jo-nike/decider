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
- **COCO's photos are widely used,** so they may have been in any model's training data all along. The drawn images
  cannot have been, before publication.
- **`gsm_isomorph` measures less than it seems.** Its wrong options are computed from the right one (one more, twice as
  much, and so on), so a rule that looks only at the options and never at the problem finds the answer 96 to 99% of the
  time. It is 169 cases, all in the stress part. They stay in, because the test was run with them.
- **Expected answers can be wrong.** Those of the text cases and the drawings are computed. Those of the photos come from
  COCO's labels, which miss things: of the 60 photo questions Qwen4 got wrong, Jev 1.16 got 38 wrong as well.

## Text: `fresh10k`

Every case is made by code: 47 families, from delivery cut-offs and access rules to grid puzzles and vote counts. A family
draws a small world, computes the expected answers from it, and writes it out as text or JSON. The answers never come from
the written text. For each family, `specs/families/` describes the rules and `tests/gens/solver_*.py` solves them a second
time, written from the description alone.

- **Fair** cases state what is needed. **Stress** cases leave arithmetic and dates to the model, are longer, and have up to
  255 options. Most worlds come in both forms.
- About a quarter of the cases are the **dev** part, for tuning. Scores are for the other three quarters, the **test** part.
  A case and its variants are always in the same part.

A line in `cases/fresh10k/*.jsonl.gz` is one case: `request` is what is sent, `gold` the expected answers, `meta` and
`provenance` say what it is and how it was made.

## Images

1,000 images with three questions each: two yes/no and one choice of five. 500 are drawn by `src/bench/draw.py` (receipts,
status panels, bar charts, gauges, shapes to count) and are in `images/drawn`. 500 are photos from COCO val2017.

**The photos are not in this repository**, because they are not ours to give away. `images/questions.jsonl` has each
photo's name, licence and Flickr link, and our questions. The first run fetches the photos from COCO (82 MB) and checks
them against their hashes. Each photo keeps its own licence; many do not allow commercial use or changes.

## Grading

`src/bench/score.py` is short and has no dependencies. Yes means a probability of 0.5 or more. A choice is the most probable
option, a score the most probable level. Broken or missing answers are wrong.

## How far the published runs go

`../results` has one file of totals per run and the answers next to it. A version of a model, prompt and server is run once
on the test part, and the run is published however it comes out. Tuning used other cases, which are private. Dates are in UTC. `speed.json` also has times measured beside coding agents; those used private cases and a recorded session, so they
cannot be repeated from here.

Comments in `src/s1bench` and in the specs sometimes mention files that are not here. They belong to a larger private
benchmark from which this part is copied. Please report mistakes as issues.

## Licence and credits

The code is MIT, like the rest of the repository. Cases, questions, drawn images and answers are
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See `NOTICE` in the main folder for COCO, GSM8K, Decision Index
and Clef.
