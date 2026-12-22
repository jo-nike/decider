# G18 `catalog`: one lookup over a large catalog of near-duplicate options

Domain `core_skills`, category `G18_catalog`, default 150 cases (75 worlds, each rendered fair
then stress). Generator `src/s1bench/gens/g18_catalog.py`, version 1.

A world is a catalog of entries whose descriptions differ in small details, plus one query. There
are three kinds of catalog:

- `station`: a depot routing guide. Each entry serves one postal **area** (the first two
  characters of a Canadian FSA, e.g. `H2`), one **service**, one pickup **window**, and a range of
  FSA third letters (e.g. `H2E–H2K`). Question: which depot entry serves this pickup?
- `sku`: a fastener catalog. Each entry is one **type**, **thread**, **length**, **material** and
  box quantity (**pack**). No numeric range. Question: which SKU matches the requested item?
- `tariff`: a freight rate guide. Each entry is one **zone**, **service**, **commodity** class
  and a weight band (e.g. `2–5 kg`). Question: which tariff line applies to this shipment?

Each case asks exactly one choice question; its options are catalog entries keyed by their `id`.

## World schema

A world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `kind` | `"station"` \| `"sku"` \| `"tariff"` | catalog kind |
| `attrs` | list of str | the categorical attribute names, in order: station `["area", "service", "window"]`; sku `["type", "thread", "length", "material", "pack"]`; tariff `["zone", "service", "commodity"]` |
| `band` | null or object | null for `sku`; otherwise `{"unit": ..., "rule": ...}` |
| `band.unit` | `"fsa_letter_index"` \| `"g"` | station: index into the letter list below; tariff: grams |
| `band.rule` | `"upper_exclusive"` \| `"lower_exclusive"` | boundary convention of every band in the world (see gold rules) |
| `query.attrs` | object attr -> str | the query's value for every name in `attrs` (already normalised into catalog vocabulary) |
| `query.value` | int or null | null for `sku`; station: FSA third-letter index 0-19; tariff: billable weight in grams (a multiple of 10) |
| `query.raw` | object | *render only*: raw forms for the stress rendering (station `postal`, `street`, `day`, `time`, `service`; tariff `pieces` (list of grams summing to `query.value`), `transit`, `contents`; sku `length`, `thread`, `material`). They are consistent with `query.attrs`/`query.value` |
| `catalog` | list of 60-255 objects | every entry, in the written order of the stress options |
| `catalog[i].id` | str | option id, unique within the world: station three capitals other than I and O plus a digit 1-9 (e.g. `WKH6`), sku `XX-ddddd` (e.g. `QF-40218`), tariff `TL-dddd` or `Rddd[A-H]` |
| `catalog[i].attrs` | object attr -> str | the entry's value for every name in `attrs` |
| `catalog[i].band` | `[lo, hi]` ints, or null | null for `sku`; `lo < hi`, same unit as `query.value` |
| `catalog[i].label` | str | *render only*: depot name (station), base rate (tariff) or unit price (sku) |
| `fair_ids` | list of 20-50 str | ids of the fair shortlist, a subset of the catalog ids that always holds the gold |
| `pattern` | str | *render only*: construction pattern (`control`, `similar`, `onechar`, `boundary`, `similar_onechar`, `boundary_similar`) |
| `surface.seed` | int | sets the question id (below) and render-only wording |

FSA letter list (index 0-19): `A B C E G H J K L M N P R S T V W X Y Z` (the letters Canada Post
uses in the third FSA position, in alphabetical order). A station value or band endpoint `i` is
the letter at index `i`; comparing indices is comparing letters alphabetically.

Attribute values are compared as exact strings. Vocabulary (informative): station area from
`G1 G2 G3 G6 G7 G8 H1 H2 H3 H4 H7 H8 H9 J2 J3 J4 J7`, service from `parcel freight returns
cold-chain`, window from `AM PM SAT`; sku type from `hex bolt`, `carriage bolt`, `socket cap screw`,
`flange bolt`, thread `M5 M6 M8 M10 M12`, length `16 mm` ... `60 mm`, material `A2 stainless`,
`A4 stainless`, `zinc-plated steel`, `hot-dip galvanized`, pack `25 50 100 200`; tariff zone
`Z1`-`Z9`, service `Priority Express Ground Economy`, commodity `general fragile perishable
dg-limited`.

## Question

Exactly one question, type `choice`. Its id depends on `kind` and the parity of `surface.seed`:

| kind | `surface.seed` even | odd |
|---|---|---|
| station | `depot` | `station` |
| sku | `sku` | `item` |
| tariff | `line` | `rate` |

Options: the ids of the shown entries (fair: `fair_ids`; stress: every catalog id), each with a
description built from that entry. Both renderings use the same question id and instructions.

## Gold rules

An entry **matches** the query when both hold:

1. for every name `a` in `attrs`: `entry.attrs[a] == query.attrs[a]` (exact string equality);
2. `entry.band` is null, or `query.value` lies in `entry.band = [lo, hi]` under `band.rule`:
   - `upper_exclusive`: `lo <= value < hi` (the lower endpoint is in the band, the upper is not);
   - `lower_exclusive`: `lo < value <= hi` (the upper endpoint is in the band, the lower is not).

Bands of one world share endpoints with their neighbours (one band's `hi` is the next band's
`lo`), and the rule decides which band owns a shared endpoint.

The gold is the `id` of the matching entry. Every generated world has **exactly one** matching
entry over the full catalog (and the gold is always in `fair_ids`, so the fair shortlist has the
same unique match). A world with zero or several matches is invalid; `solve` raises an error.

`solve(world)` returns `{<question id>: <gold id>}`.

## Renderings

Both renderings state the matching rule ("all attributes equal and the value in the band"),
that exactly one entry matches, and, for banded kinds, the boundary convention with a worked
example (`H2R–H2W includes its first prefix and excludes its last`, or `a band written 2–5 kg
excludes 2 kg and includes 5 kg`). Option descriptions are identical in both renderings: one of
three per-world templates (a sentence, a JSON object, a pipe-separated line). Station bands are
written as prefixes `<area><letter lo>–<area><letter hi>`, tariff bands as `<lo>–<hi> kg`.

- **fair** (`prose`, `json`, `table` or `log`): the shortlist (`fair_ids`, 20-50 options, holding
  the gold and every lure) and the query already normalised: station `FSA: H2J (area H2, third
  letter J)`, `service`, `pickup window`; tariff `zone`, `service`, `commodity class`,
  `billable weight: 5 kg (sum of 3 pieces)`; sku `type`, `thread`, `length`, `material`,
  `box quantity`.
- **stress** (`json`, `log`, `email` or `table`): the full catalog (60-255 options) and raw values:
  station a street address with the full postal code (with or without the space, sometimes lower
  case), a pickup day and 24-hour time, and the service in words, with rules for the FSA (first
  three characters), the window (Saturday -> `SAT`; weekdays before 12:00 -> `AM`, from 12:00 ->
  `PM`; generated times avoid 11:51-12:09) and a service glossary; tariff piece weights in mixed
  `g`/`kg` that the reader sums, the destination zone as a number (`Zn`), the promised transit
  time and a contents description, with service and commodity glossaries; sku a free-text request
  with the thread as a diameter (`8 mm diameter thread` = `M8`), the length in mm or cm and the
  material as a steel type (`type 304` = `A2 stainless`, `type 316` = `A4 stainless`).

## Knobs and traps

`meta.traps` lists the traps that fire over the options shown in that rendering; `meta.control`
is true exactly when none fires. Lures are always in the shortlist and the catalog holds no
unplanned lure, so both renderings of a world carry the same traps.

| Trap | Fires when a shown entry other than the gold ... |
|---|---|
| `range_boundary` | has all attributes equal to the query and contains `query.value` under the **opposite** rule (the value sits on the endpoint the gold shares with it) |
| `one_character_difference` | contains the value under the true rule and differs from the query in exactly one attribute whose two values have the same length and differ in exactly one character (`H2`/`H3`, `AM`/`PM`, `M6`/`M8`, `A2 stainless`/`A4 stainless`, `Z3`/`Z8`) |
| `similar_description` | contains the value under the true rule and differs in exactly one attribute whose values are not one character apart (`parcel`/`returns`, `Ground`/`Express`) |

Controls (3 of every 8 worlds) have no such entry: the nearest entries differ in at least two
details (tag `shape:similar_description`), and the value sits strictly inside the gold band (tag
`shape:range_boundary` added when it is within one letter or 100 g of an endpoint). `sku` worlds
cannot carry `range_boundary`; their boundary patterns become one-character patterns.

Sampling (informative): `balanced_slot` picks the kind, the pattern, and deciles of the gold's
rank in Clef's sorted option order, separately for the shortlist and the full catalog. The
catalog is a subset of the attribute x band grid; ids are drawn, sorted, and the gold and
shortlist ids are placed to hit the planned ranks.

Difficulty: traps fired -> `2 + min(2, traps)`; controls 1 (fair, under 30 options) or 2; stress
adds 1, and 1 more with 150 or more options; capped at 5.
