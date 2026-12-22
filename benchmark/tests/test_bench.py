"""The small scorer and runner, and that the published totals follow from the published answers."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from bench import data, tables
from bench.cli import recount
from bench.run import Client, ask_image, ask_text, run
from bench.score import right, score_images, score_text

NOUL = {"type": "noul", "instructions": "Late?"}
CHOICE = {"type": "choice", "instructions": "Which?", "criteria": {"b": "", "a": "", "c": ""}}
SCORE = {"type": "score", "instructions": "How bad?", "criteria": ["fine", "poor", "bad"]}


def choice(name: str, **probs: float) -> dict:
    return {"type": "choice", "choice": name, "probabilities": probs}


def score(value: float, *probs: float) -> dict:
    return {"type": "score", "score": value, "probabilities": {str(i): p for i, p in enumerate(probs)}}


@pytest.mark.parametrize(
    ("question", "gold", "answer", "expected"),
    [
        (NOUL, True, {"type": "noul", "noul": 0.5}, True),
        (NOUL, False, {"type": "noul", "noul": 0.5}, False),
        (NOUL, False, {"type": "noul", "noul": 0.49}, True),
        (NOUL, True, {"type": "noul", "noul": 1.2}, False),
        (NOUL, True, {"type": "choice", "noul": 0.9}, False),
        (NOUL, True, None, False),
        (CHOICE, "a", choice("a", a=0.6, b=0.3, c=0.1), True),
        (CHOICE, "a", choice("b", a=0.6, b=0.3, c=0.1), False),  # names another option than its own best
        (CHOICE, "b", choice("b", a=0.4, b=0.4, c=0.2), True),  # a tie goes to the named option
        (CHOICE, "a", choice("a", a=0.9, b=0.1), False),  # an option is missing
        (CHOICE, "a", choice("a", a=0.9, b=0.3, c=0.1), False),  # does not add up to 1
        (SCORE, 2, score(1.7, 0.1, 0.1, 0.8), True),
        (SCORE, 1, score(1.2, 0.0, 0.5, 0.5), True),  # a tie goes to the level nearest the expected score
        (SCORE, 0, score(1.7, 0.1, 0.1, 0.8), False),
    ],
)
def test_grading(question, gold, answer, expected):
    assert right(question, {"answer": gold}, answer) is expected


def test_a_tolerance_counts_in_levels():
    assert right(SCORE, {"answer": 1, "tolerance": 1}, score(1.7, 0.1, 0.1, 0.8))


@pytest.fixture
def server():
    """Says yes with 0.9 and takes the first option. The second request fails once, the state "broken" always."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            status, reply = 200, {"answers": {}}
            if len(seen) == 2:
                status = 529
            elif body["state"] == "broken":
                status = 422
            for name, q in body["questions"].items():
                if q["type"] == "noul":
                    reply["answers"][name] = {"type": "noul", "noul": 0.9}
                else:
                    first, *rest = q["criteria"]
                    reply["answers"][name] = choice(first, **{first: 1.0}, **dict.fromkeys(rest, 0.0)) | {
                        "confidence": 1.0
                    }
            out = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Retry-After", "0")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{http.server_address[1]}/v1/systemone", seen
    http.shutdown()


def case(name: str, state: str) -> dict:
    return {"id": name, "split": "test", "regime": "fair", "meta": {"category": "G00_x"},
            "request": {"state": state, "questions": {"late": NOUL, "which": CHOICE}},
            "gold": {"late": {"answer": True}, "which": {"answer": "a"}}}  # fmt: skip


def test_a_run_goes_on_where_it_stopped(server, tmp_path):
    url, seen = server
    cases, out = [case("one", "x"), case("two", "broken"), case("three", "y")], tmp_path / "a.jsonl"
    done = run(cases, lambda c: c["id"], ask_text(Client(url, "m")), out, 1)
    assert set(done) == {"one", "three"} and len(seen) == 4 and seen[0]["model"] == "m"
    cases[1]["request"]["state"] = "mended"
    done = run(cases, lambda c: c["id"], ask_text(Client(url, "m")), out, 1)
    assert set(done) == {"one", "two", "three"} and len(seen) == 5
    totals = score_text(cases, done)["fair"]
    assert totals["questions"] == [3, 6] and totals["cases"] == [0, 3] and totals["types"]["noul"] == [3, 3]


def test_a_server_in_trouble_is_named_at_once(server, monkeypatch, capsys):
    """Not after five tries, which take minutes when the server asks for 30 seconds between them."""
    said = []
    monkeypatch.setattr("bench.run.time.sleep", lambda s: said.append(capsys.readouterr().out))
    client = Client("http://localhost/v1/systemone", None)
    assert client.http.timeout.connect == 10  # some systems swallow a connection instead of refusing it

    def off(request):
        raise httpx.ConnectError("refused")

    client.http = httpx.Client(transport=httpx.MockTransport(off))
    for _ in range(2):
        assert client.ask({"state": "x", "questions": {}})[0] is None
    assert "ConnectError" in said[0] and not any(said[1:])
    url, seen = server
    seen.append("the next request is the second, which fails once")
    said.clear()
    assert Client(url, None).ask({"state": "x", "questions": {}})[0] == {}
    assert len(said) == 1 and "HTTP 529" in said[0]


def test_older_and_new_families_add_up_to_all():
    results = tables.load(data.RESULTS)
    rows = [row.split(" | ") for row in tables.old_and_new(results).splitlines()[2:]]
    asked = [int(row[1].replace(",", "")) for row in rows]
    scores = results[f"fresh10k/{tables.SERVICE}"]["totals"]["scores"]
    assert asked[0] + asked[1] == scores["fair"]["questions"][1]
    assert asked[2] + asked[3] == scores["stress"]["questions"][1]


def test_an_image_is_sent_and_scored(server, tmp_path):
    url, seen = server
    image = next(i for i in data.image_questions() if i["group"] == "receipt")
    done = run([image], lambda i: i["file"], ask_image(Client(url, None)), tmp_path / "a.jsonl", 1)
    reference = seen[0]["state"]["image"]
    assert seen[0]["assets"][reference]["data_base64"].startswith("/9j/") and "model" not in seen[0]
    assert score_images([image], done)["drawn"]["questions"][1] == 3


@pytest.mark.parametrize(
    ("file", "blocks"),
    [
        (data.HOME.parent / "README.md", tables.main_blocks),
        (data.HOME / "README.md", tables.benchmark_blocks),
    ],
    ids=["main", "benchmark"],
)
def test_the_tables_are_those_of_the_results(file, blocks):
    assert file.read_text() == tables.fill(file.read_text(), blocks(tables.load(data.RESULTS)))


def test_the_services_own_run_takes_over_and_the_scripts_stays_named():
    results = tables.load(data.RESULTS)
    script = results[f"fresh10k/{tables.SCRIPT}"]
    own = script | {
        "title": "Qwen4 through this service",
        "through": "this service",
        "prompt": "p2",
        "service": "1.2.3",
    }
    text = tables.quality(results | {f"fresh10k/{tables.SERVICE}": own})
    fair = tables.percent(script["totals"]["scores"]["fair"]["questions"])
    assert "| decider |" in text and "version 1.2.3" in text and f"own text run got {fair} and" in text
    assert "not yet through the service" not in text
    without_jev = {k: v for k, v in results.items() if "jev" not in k}
    for blocks in (tables.main_blocks, tables.benchmark_blocks):
        assert "Jev" not in "".join(blocks(without_jev).values())


PUBLISHED = sorted(f for test in ("fresh10k", "images") for f in (data.RESULTS / test).glob("*.json"))


@pytest.mark.parametrize("file", PUBLISHED, ids=lambda f: f"{f.parent.name}-{f.stem}")
def test_published_totals_follow_from_the_answers(file):
    assert json.loads(file.read_text())["totals"] == json.loads(json.dumps(recount(file)))
