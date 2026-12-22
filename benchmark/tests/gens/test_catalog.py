"""G18 `catalog`: hand-worked gold fixtures, trap readers and rendering checks.

Spec: specs/families/catalog.md. FSA letter indices used below:
A0 B1 C2 E3 G4 H5 J6 K7 L8 M9 N10 P11 R12 S13 T14 V15 W16 X17 Y18 Z19.
"""

from __future__ import annotations

import copy
import random
import re
from functools import cache
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g18_catalog import FSA_LETTERS, _fired
from s1bench.schema import clef_option_order
from s1bench.tokens import render

GEN = get_generator("catalog")


def _entry(entry_id: str, attrs: dict[str, str], band: list[int] | None = None) -> dict[str, Any]:
    return {"id": entry_id, "attrs": attrs, "band": band, "label": "x"}


def _world(
    kind: str,
    query: dict[str, str],
    value: int | None,
    catalog: list[dict[str, Any]],
    rule: str | None = None,
    seed: int = 2,
) -> dict[str, Any]:
    attrs = {
        "station": ["area", "service", "window"],
        "sku": ["type", "thread", "length", "material", "pack"],
        "tariff": ["zone", "service", "commodity"],
    }[kind]
    unit = {"station": "fsa_letter_index", "tariff": "g"}.get(kind)
    return {
        "kind": kind,
        "attrs": attrs,
        "band": None if rule is None else {"unit": unit, "rule": rule},
        "query": {"attrs": query, "value": value, "raw": {}},
        "catalog": catalog,
        "fair_ids": [e["id"] for e in catalog],
        "pattern": "control",
        "surface": {"seed": seed},
    }


def _st(area: str, service: str = "parcel", window: str = "AM") -> dict[str, str]:
    return {"area": area, "service": service, "window": window}


def test_letter_list():
    assert FSA_LETTERS.index("J") == 6 and FSA_LETTERS.index("P") == 11 and len(FSA_LETTERS) == 20


def test_station_value_on_shared_endpoint_upper_exclusive():
    # Query: H2J (index 6), parcel, AM. Bands E–J = [3, 6] (KLM1) and J–P = [6, 11] (QRS2) share J.
    # upper_exclusive: [3, 6) excludes 6, [6, 11) includes 6 -> QRS2. The margin to the endpoint is
    # exactly 0, so KLM1 is a range_boundary lure (it would own J under lower_exclusive).
    # TUV3 (H3, J–P, parcel, AM) differs only in the area by one character -> onechar lure.
    catalog = [
        _entry("KLM1", _st("H2"), [3, 6]),
        _entry("QRS2", _st("H2"), [6, 11]),
        _entry("TUV3", _st("H3"), [6, 11]),
        _entry("ABC4", _st("H2", "freight", "PM"), [6, 11]),  # two details differ: not a lure
    ]
    world = _world("station", _st("H2"), 6, catalog, "upper_exclusive")
    assert GEN.solve(world) == {"depot": "QRS2"}
    assert _fired(world) == ["one_character_difference", "range_boundary"]
    # The same world under lower_exclusive: (3, 6] owns J -> KLM1; QRS2 becomes the boundary lure.
    # TUV3's band (6, 11] no longer contains J, so it is no lure any more.
    world["band"]["rule"] = "lower_exclusive"
    assert GEN.solve(world) == {"depot": "KLM1"}
    assert _fired(world) == ["range_boundary"]


def test_tariff_weight_exactly_on_band_limit_lower_exclusive():
    # Billable weight 5,000 g. Bands 2–5 kg (2000, 5000] and 5–10 kg (5000, 10000], lower_exclusive:
    # 5000 is in (2000, 5000] -> TL-2201 (Z3, Express, fragile). TL-2202 (5–10 kg, same attributes)
    # would hold it under upper_exclusive: range_boundary. TL-2203 is Z8 (one character from Z3)
    # in 2–5 kg: one_character_difference. TL-2204 Ground instead of Express: similar_description.
    q = {"zone": "Z3", "service": "Express", "commodity": "fragile"}
    catalog = [
        _entry("TL-2204", {**q, "service": "Ground"}, [2000, 5000]),
        _entry("TL-2202", q, [5000, 10000]),
        _entry("TL-2201", q, [2000, 5000]),
        _entry("TL-2203", {**q, "zone": "Z8"}, [2000, 5000]),
        _entry("TL-2205", q, [0, 2000]),
    ]
    world = _world("tariff", q, 5000, catalog, "lower_exclusive", seed=7)
    assert GEN.solve(world) == {"rate": "TL-2201"}
    assert _fired(world) == ["one_character_difference", "range_boundary", "similar_description"]
    # One gram class lighter (4,990 g) is strictly inside 2–5 kg: same gold, no boundary lure.
    world["query"]["value"] = 4990
    assert GEN.solve(world) == {"rate": "TL-2201"}
    assert "range_boundary" not in _fired(world)


def test_tariff_lowest_band_upper_exclusive_zero_start():
    # upper_exclusive, value 1,990 g: 0–2 kg is [0, 2000) -> holds 1990 -> R101A. 2–5 kg [2000, 5000)
    # does not. Weight 2,000 g exactly would move to R102B (lower limit included).
    q = {"zone": "Z1", "service": "Ground", "commodity": "general"}
    catalog = [_entry("R102B", q, [2000, 5000]), _entry("R101A", q, [0, 2000])]
    world = _world("tariff", q, 1990, catalog, "upper_exclusive")
    assert GEN.solve(world) == {"line": "R101A"}
    world["query"]["value"] = 2000
    assert GEN.solve(world) == {"line": "R102B"}


def test_sku_smallest_catalog_and_one_character_lures():
    # Smallest feasible catalog: two entries. QF-10001 is the request exactly (hex bolt M8 x 30 mm,
    # A2 stainless, box of 100). QF-10002 differs only in the material A2 -> A4 (one character):
    # one_character_difference.
    q = {"type": "hex bolt", "thread": "M8", "length": "30 mm", "material": "A2 stainless", "pack": "100"}
    catalog = [_entry("QF-10002", {**q, "material": "A4 stainless"}), _entry("QF-10001", q)]
    world = _world("sku", q, None, catalog, seed=4)
    assert GEN.solve(world) == {"sku": "QF-10001"}
    assert _fired(world) == ["one_character_difference"]
    # Swap the lure for a box of 50 instead of 100 ("50" vs "100": not one character apart): the
    # trap becomes similar_description.
    catalog[0]["attrs"] = {**q, "pack": "50"}
    assert _fired(world) == ["similar_description"]
    # A lure differing in two details (M6 and 35 mm) fires nothing: a control.
    catalog[0]["attrs"] = {**q, "thread": "M6", "length": "35 mm"}
    assert _fired(world) == []
    assert GEN.solve(world) == {"sku": "QF-10001"}


def test_tie_between_two_matching_entries_is_invalid():
    # Two entries with identical attributes and bands both match H2K (index 7): no unique gold.
    catalog = [_entry("AAA1", _st("H2"), [6, 11]), _entry("BBB2", _st("H2"), [6, 11])]
    world = _world("station", _st("H2"), 7, catalog, "upper_exclusive")
    with pytest.raises(ValueError, match="2 entries match"):
        GEN.solve(world)
    # No entry at all (window PM wanted, only AM entries): also invalid.
    world["catalog"] = [catalog[0]]
    world["query"]["attrs"] = _st("H2", window="PM")
    with pytest.raises(ValueError, match="0 entries match"):
        GEN.solve(world)


def test_station_interior_value_and_qid_parity():
    # H2M (index 9) in J–P [6, 11] under either rule -> XYZ9; odd seed -> question id "station".
    catalog = [_entry("XYZ9", _st("H2", "returns", "SAT"), [6, 11]), _entry("XYZ8", _st("H2"), [6, 11])]
    world = _world("station", _st("H2", "returns", "SAT"), 9, catalog, "lower_exclusive", seed=5)
    assert GEN.solve(world) == {"station": "XYZ9"}
    assert _fired(world) == []  # XYZ8 differs in two details (service and window)


# ---- generated worlds and rendering ---------------------------------------------------------


@cache
def _generated(n: int = 48) -> list[tuple[dict[str, Any], list[Any]]]:
    out = []
    for index in range(n):
        world = GEN.sample_world(GEN.world_rng(21, index), index)
        out.append((world, GEN.cases_for_world(21, index)))
    return out


@pytest.mark.parametrize("index", range(48))
def test_fair_has_precomputed_facts_and_stress_does_not(index):
    world, cases = _generated()[index]
    fair, stress = (render(c.request["state"]) for c in cases)
    q = world["query"]
    kind = world["kind"]
    if kind == "tariff":
        total = q["value"]
        assert sum(q["raw"]["pieces"]) == total
        assert f"(sum of {len(q['raw']['pieces'])} pieces)" in fair and "(sum of" not in stress
        assert "sum of all piece weights" in stress
        assert "sum of all piece weights" not in fair
    elif kind == "station":
        fsa = q["attrs"]["area"] + FSA_LETTERS[q["value"]]
        assert f"{fsa} (area {q['attrs']['area']}, third letter" in fair
        assert "third letter " + FSA_LETTERS[q["value"]] not in stress
        assert q["raw"]["time"] in stress and q["raw"]["time"] not in fair
    else:
        assert q["attrs"]["material"] in fair
        assert q["raw"]["thread"] in stress and q["raw"]["thread"] not in fair
        assert "nominal diameter" in stress and "nominal diameter" not in fair
    if world["band"]:
        upper = world["band"]["rule"] == "upper_exclusive"
        pattern = {
            ("station", True): r"includes its first prefix and excludes its last",
            ("station", False): r"excludes its first prefix and includes its last",
            ("tariff", True): r"includes \d+ kg and excludes|include their lower limit and exclude",
            ("tariff", False): r"excludes \d+ kg and includes|exclude their lower limit and include",
        }[(kind, upper)]
        for text in (fair, stress):
            assert re.search(pattern, text), text


def test_ids_options_and_meta_as_documented():
    expected_qid = {"station": ("depot", "station"), "sku": ("sku", "item"), "tariff": ("line", "rate")}
    positions = set()
    for world, cases in _generated():
        fair, stress = cases
        assert (fair.regime, stress.regime) == ("fair", "stress")
        qid = expected_qid[world["kind"]][world["surface"]["seed"] % 2]
        assert list(fair.questions) == [qid] and list(stress.questions) == [qid]
        assert fair.questions[qid]["instructions"] == stress.questions[qid]["instructions"]
        f_opts, s_opts = fair.questions[qid]["criteria"], stress.questions[qid]["criteria"]
        assert set(f_opts) == set(world["fair_ids"]) and 20 <= len(f_opts) <= 50
        assert set(s_opts) == {e["id"] for e in world["catalog"]} and 60 <= len(s_opts) <= 255
        assert all(f_opts[k] == s_opts[k] for k in f_opts)  # same descriptions
        gold = GEN.solve(world)[qid]
        assert fair.gold[qid].answer == gold == stress.gold[qid].answer and gold in f_opts
        positions.add(clef_option_order(fair.questions[qid]).index(str(gold)))
        for case in cases:
            assert case.meta.control == (not case.meta.traps)
            assert case.meta.traps == fair.meta.traps
            if case.meta.control:
                assert "shape:similar_description" in case.meta.tags
    assert 0 not in positions or len(positions) > 10  # the gold does not always sort first


def test_traps_and_controls_both_occur():
    seen: set[str] = set()
    controls = 0
    for _, cases in _generated():
        seen.update(cases[0].meta.traps)
        controls += cases[0].meta.control
    assert seen == {"one_character_difference", "range_boundary", "similar_description"}
    assert controls >= 12  # at least 25% of 48


def test_solve_reads_only_the_world():
    world, _ = _generated()[3]
    trimmed = copy.deepcopy(world)
    trimmed["query"]["raw"] = {}
    for entry in trimmed["catalog"]:
        entry["label"] = ""
    assert GEN.solve(trimmed) == GEN.solve(world)


def test_render_is_deterministic_per_regime():
    world = GEN.sample_world(GEN.world_rng(4, 2), 2)
    a = GEN.render(world, "stress", random.Random("x"))
    b = GEN.render(world, "stress", random.Random("x"))
    assert a.request == b.request
