# G10 `access_rules`: firewall and access-policy evaluation

Domain `core_skills`, category `G10_access_rules`, generator `access_rules@1`, default count 150
cases (75 worlds, each rendered fair then stress).

A world is a rule list (allow or deny, protocol, source CIDR block, destination port or port
range), an evaluation semantics (first match, deny overrides, or most specific source prefix), a
default action, and 1-6 requests (source IP, protocol, destination port). Each request is one
yes/no question: is it allowed? This document is complete: `solve(world)` can be written from it
alone.

## World schema

The world is a JSON object. Fields marked *render only* never affect the gold.

| Field | Type | Meaning |
|---|---|---|
| `theme` | string | *render only*: `firewall`, `acl` or `policy` (vocabulary such as ACCEPT/DROP, permit/deny, Allow/Deny). |
| `semantics` | string | `first_match`, `deny_overrides` or `most_specific` (rules below). |
| `default` | string | `allow` or `deny`: the decision for a request that matches no rule. |
| `rules` | list of rule objects | 3-12 rules in listed order. |
| `requests` | list of request objects | 1-6 requests, one question each. |
| `surface` | object | *render only*: `{"seed": int}` (organisation, device, label style, question wording). |

### Rule object

| Field | Type | Meaning |
|---|---|---|
| `no` | int | Rule number; rules are numbered 1..n in listed order, so `rules[i]["no"] == i + 1`. |
| `action` | string | `allow` or `deny`. |
| `protocol` | string | `tcp`, `udp` or `any`. |
| `source` | string | A canonical IPv4 CIDR `a.b.c.d/p` (host bits are zero, `p` from 8 to 30), or `any`. |
| `ports` | `[lo, hi]` or the string `any` | Destination port range, integers with `1 <= lo <= hi <= 65535`. A single port is `[p, p]`. |

Rules may duplicate each other; several rules may share a source block or port range, and source
blocks are often nested (a /28 inside a /17 inside the /16 zone).

### Request object

| Field | Type | Meaning |
|---|---|---|
| `qid` | string | The question id: `allowed_1`, `allowed_2`, ... in list order. |
| `source` | string | Source IPv4 address, dotted quad. Last octet is never 0 or 255. |
| `protocol` | string | `tcp` or `udp` (never `any`). |
| `port` | int | Destination port, 1-65535. |

Addresses come from the private ranges 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16 and the
documentation ranges 192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24. No two requests in a world are
identical (source, protocol, port).

## Gold rules

### Matching

A rule **matches** a request when all three hold:

1. **Protocol**: `rule.protocol == "any"` or `rule.protocol == request.protocol`.
2. **Source**: `rule.source == "any"`, or the request's source address lies inside the CIDR block:
   with `p` the prefix length and `mask` the top `p` bits set,
   `int(request.source) & mask == int(network address)`. Both the network address and the last
   address of the block are inside it.
3. **Port**: `rule.ports == "any"`, or `lo <= request.port <= hi` (both endpoints inclusive).

The **specificity** of a rule is its source prefix length `p`; a source of `any` has specificity 0.
Protocol and port do not affect specificity.

### Decision

Let `M` be the matching rules in listed order. If `M` is empty, the request is allowed iff
`default == "allow"`, under every semantics. Otherwise:

- `first_match`: the request is allowed iff the first rule of `M` (lowest `no`) has action `allow`.
- `deny_overrides`: the request is allowed iff every rule in `M` has action `allow` (one matching
  `deny` anywhere denies it; order is irrelevant).
- `most_specific`: let `s` be the largest specificity among `M`; the request is allowed iff every
  rule in `M` with specificity `s` has action `allow`. Ties at the top specificity that disagree
  resolve to deny; order is irrelevant.

### Questions

| Id | Type | Asked | Gold |
|---|---|---|---|
| `allowed_<k>` (k = 1..n) | noul | one per request, in request order | `true` iff request k is allowed by the decision above |

`criteria`: `true` "<label> is allowed", `false` "<label> is denied". There are no choice or score
questions and no constraints. `solve(world)` returns `{request.qid: bool}` for every request.

## Construction and balance (informative)

- Each request's label is fixed first: `balanced_slot("access_rules", index, 2, salt="allowed<k>")`
  (k from 0) gives true for slot 0. The request count is drawn uniformly in 1-6. Noul gold is true
  about 50% of the time.
- `balanced_slot(..., 3, salt="semantics")` picks the semantics and
  `balanced_slot(..., 8, salt="pattern")` the pattern: control (2 of 8), semantics (2),
  overlapping_cidrs, port_range_boundary, any_wildcard, combo (semantics plus one matching trap).
- Rules: 1-2 address zones, each holding 1-3 chains of nested canonical blocks (prefix lengths up to
  /30, often not octet-aligned); 2-4 shared protocol/port shapes (single well-known ports, round or
  irregular ranges, any); about 12% of rules have source `any`; default deny 70%.
- Requests are drawn from a pool of candidates biased toward block edges (network address, last
  address, one outside) and port range endpoints (lo, hi, lo-1, hi+1), then each request slot takes
  a candidate with its fixed label and the pattern's trap requirement. If the rule draw cannot host
  every label, new rules are drawn; labels never change.
- Under `deny_overrides` an allowed request has only allowing matches, so every semantics agrees on
  it; the semantics trap is placed on a denied request (and skipped when every label is true).

### Traps (computed, not just intended)

Each rendering is evaluated by one naive reader per trap; a trap is listed in `meta.traps` only
when its reader decides at least one request differently from the gold, and `meta.control` is true
exactly when none does. Fair states list the matching rules, so in fair renderings only
`semantics_flip` can fire; the other three are stress traps.

| Trap | Naive reader |
|---|---|
| `semantics_flip` | applies one of the two other semantics (exact matching) |
| `overlapping_cidrs` | judges source blocks at octet granularity: the prefix length rounded up, or rounded down, to a multiple of 8 (so 172.16.16.0/20 read as 172.16.16.0/24 or as 172.16.0.0/16) |
| `port_range_boundary` | treats a range `lo-hi` with `lo < hi` as excluding both endpoints |
| `any_wildcard` | treats every rule with a wildcard field (source, protocol or ports `any`) as matching nothing |

Controls (no trap fires) carry `shape:<trap>` tags for the trap-shaped features present: a request
matching two or more rules (`semantics_flip`), a matching rule with a non-octet-aligned prefix
(`overlapping_cidrs`), a matching wildcard rule (`any_wildcard`), a request port equal to a range
endpoint (`port_range_boundary`). Every case is also tagged with its semantics and `default_<action>`.

Difficulty: no trap 1 (every request matches at most one rule) or 2; one trap 3; two or more 4;
stress adds 1 (at most 5).

## Renderings

Both regimes state the evaluation semantics in full (with the tie rule for `most_specific` and
"any = /0"), the matching rule (protocol, source block, port range; ranges include both
endpoints; the wildcard spellings in use), what each action word means, and the default action.
They list the rules as rule 1..n and the requests by label, and ask the same questions with the same
ids, instructions and criteria.

- **fair**: protocols and wildcards spelled `any`, ranges `lo-hi`. A "Precomputed matches" note
  explains, and each request carries, the list of matching rules with their prefix lengths
  ("matches rules 2 (/30) and 3 (/0)", "matches no rule"). The decision itself is not given.
- **stress**: no matches given. Ranges written `lo-hi` or `lo:hi`; source wildcard `any` or
  `0.0.0.0/0`; protocol wildcard `any`, `all` or `*`; rule hit counters and comments, source ports
  and packet lengths as filler.
- Formats: prose rule list, JSON (`{"policy": {...}, "requests": [...]}`), markdown tables, or a
  running-config listing with a connection log. Fictional Québec organisations and device names;
  request labels such as `R3`, `REQ-03`, `flow-3`, `C3` or `attempt 3`.
- Sizes: at most 6 questions, at most about 1,700 Clef tokens (fair and stress alike).
- Knobs: rule count 3-12, request count 1-6, prefix lengths /8-/30, semantics, default action.
