"""G10 access_rules: firewall and access-policy evaluation over CIDR blocks and port ranges.

A world is a rule list (allow or deny, protocol, source CIDR, destination port or range), an
evaluation semantics stated in the state (first match, deny overrides, or most specific source
prefix), a default action, and 1-6 requests (source IP, protocol, port). Each request is one noul
question ``allowed_<k>``. The full specification is ``specs/families/access_rules.md``.

Construction fixes every request's label first (``balanced_slot``), then draws a rule list and
picks each request from a pool of candidates that realise its label and the world's pattern
(control, or a named trap that must fire). Traps are computed, not intended: every rendering is
re-evaluated by one naive reader per trap, and a trap is listed only when its reader gets a
request wrong.
"""

from __future__ import annotations

import ipaddress
import random
from functools import cache
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

SEMANTICS = ("first_match", "deny_overrides", "most_specific")
TRAPS = ("semantics_flip", "overlapping_cidrs", "port_range_boundary", "any_wildcard")
MATCH_TRAPS = ("overlapping_cidrs", "port_range_boundary", "any_wildcard")  # stress only
PATTERNS = (
    "control",
    "control",
    "semantics",
    "semantics",
    "overlapping_cidrs",
    "port_range_boundary",
    "any_wildcard",
    "combo",
)
MAX_REQUESTS = 6

# Address space: RFC 1918 private ranges and the RFC 5737 documentation ranges.
ZONES = (
    ("10.0.0.0", 8),
    ("172.16.0.0", 12),
    ("192.168.0.0", 16),
    ("192.0.2.0", 24),
    ("198.51.100.0", 24),
    ("203.0.113.0", 24),
)
TCP_PORTS = (22, 25, 80, 389, 443, 445, 993, 1433, 1883, 3306, 3389, 5432, 5672, 6379, 8080, 8443, 9090, 9200)
UDP_PORTS = (53, 69, 123, 161, 500, 514, 1194, 4500)
RANGE_STARTS = (1024, 2000, 3000, 5000, 6000, 7000, 8000, 9000, 10000, 20000, 30000, 49152, 60000)
RANGE_WIDTHS = (10, 16, 20, 32, 50, 64, 100, 128, 200, 256, 500, 1000)

# --------------------------------------------------------------------------------------------
# Semantics (shared by solve and the naive readers)
# --------------------------------------------------------------------------------------------


def prefix_len(source: str) -> int:
    return 0 if source == "any" else int(source.split("/")[1])


@cache
def _ip_int(ip: str) -> int:
    a, b, c, d = (int(x) for x in ip.split("."))
    return (a << 24) | (b << 16) | (c << 8) | d


@cache
def _block(source: str, mode: str) -> tuple[int, int]:
    """(network int, mask int) of a CIDR as read in ``mode``."""
    addr, bits = source.split("/")
    p = int(bits)
    if mode == "octet_up":
        p = -(-p // 8) * 8
    elif mode == "octet_down":
        p = (p // 8) * 8
    mask = (0xFFFFFFFF << (32 - p)) & 0xFFFFFFFF
    return _ip_int(addr) & mask, mask


def _in_block(ip: str, source: str, mode: str) -> bool:
    if source == "any":
        return True
    net, mask = _block(source, mode if mode in ("octet_up", "octet_down") else "exact")
    return _ip_int(ip) & mask == net


def matches(rule: dict[str, Any], req: dict[str, Any], mode: str = "exact") -> bool:
    """Exact matching (``mode="exact"``) or one naive reader's matching."""
    if mode == "no_wild" and "any" in (rule["protocol"], rule["source"], rule["ports"]):
        return False
    if rule["protocol"] != "any" and rule["protocol"] != req["protocol"]:
        return False
    if not _in_block(req["source"], rule["source"], mode):
        return False
    if rule["ports"] == "any":
        return True
    lo, hi = rule["ports"]
    if mode == "open_range" and lo < hi:
        return lo < req["port"] < hi
    return lo <= req["port"] <= hi


def decide(
    rules: list[dict[str, Any]], default: str, semantics: str, req: dict[str, Any], mode: str = "exact"
) -> bool:
    """True when the request is allowed."""
    hit = [r for r in rules if matches(r, req, mode)]
    if not hit:
        return default == "allow"
    if semantics == "first_match":
        return hit[0]["action"] == "allow"
    if semantics == "deny_overrides":
        return all(r["action"] == "allow" for r in hit)
    if semantics == "most_specific":
        top = max(prefix_len(r["source"]) for r in hit)
        return all(r["action"] == "allow" for r in hit if prefix_len(r["source"]) == top)
    raise ValueError(semantics)


def _readers(semantics: str) -> dict[str, list[tuple[str, str]]]:
    """(semantics, matching mode) per trap's naive reader."""
    return {
        "semantics_flip": [(s, "exact") for s in SEMANTICS if s != semantics],
        "overlapping_cidrs": [(semantics, "octet_up"), (semantics, "octet_down")],
        "port_range_boundary": [(semantics, "open_range")],
        "any_wildcard": [(semantics, "no_wild")],
    }


def request_traps(world: dict[str, Any], req: dict[str, Any]) -> set[str]:
    """Traps whose naive reader decides this request differently from the gold."""
    rules, default, semantics = world["rules"], world["default"], world["semantics"]
    gold = decide(rules, default, semantics, req)
    fired: set[str] = set()
    for trap, readings in _readers(semantics).items():
        if any(decide(rules, default, s, req, mode) != gold for s, mode in readings):
            fired.add(trap)
    return fired


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    fired: set[str] = set()
    for req in world["requests"]:
        fired |= request_traps(world, req)
    if regime == "fair":  # fair states give the matching rules, so only the semantics can mislead
        fired &= {"semantics_flip"}
    return [t for t in TRAPS if t in fired]


def matching_rules(world: dict[str, Any], req: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in world["rules"] if matches(r, req)]


def _shapes(world: dict[str, Any]) -> list[str]:
    """Trap-shaped features present in the world (for ``shape:<trap>`` tags on controls)."""
    shapes: set[str] = set()
    for req in world["requests"]:
        hit = matching_rules(world, req)
        if len(hit) >= 2:
            shapes.add("semantics_flip")
        if any(r["source"] != "any" and prefix_len(r["source"]) % 8 for r in hit):
            shapes.add("overlapping_cidrs")
        if any("any" in (r["protocol"], r["source"], r["ports"]) for r in hit):
            shapes.add("any_wildcard")
        for r in world["rules"]:
            if r["ports"] != "any" and r["ports"][0] < r["ports"][1] and req["port"] in r["ports"]:
                shapes.add("port_range_boundary")
    return [t for t in TRAPS if t in shapes]


# --------------------------------------------------------------------------------------------
# Construction helpers
# --------------------------------------------------------------------------------------------


def _sub_block(rng: random.Random, net: ipaddress.IPv4Network, prefix: int) -> ipaddress.IPv4Network:
    span = 1 << (prefix - net.prefixlen)
    offset = rng.randrange(span) << (32 - prefix)
    return ipaddress.IPv4Network(f"{ipaddress.IPv4Address(int(net.network_address) + offset)}/{prefix}")


def _blocks(rng: random.Random) -> tuple[list[str], list[tuple[str, int]]]:
    """Distinct canonical CIDRs in nested chains inside 1-2 zones, and the zones used."""
    zones = rng.sample(ZONES, rng.choice([1, 1, 2]))
    out: list[str] = []
    for base, bits in zones:
        zone = ipaddress.IPv4Network(f"{base}/{bits}")
        for _ in range(rng.randint(1, 3)):
            net = zone if rng.random() < 0.3 else _sub_block(rng, zone, rng.randint(bits, min(30, bits + 10)))
            chain = [net]
            for _ in range(rng.randint(1, 3)):
                if net.prefixlen >= 30:
                    break
                net = _sub_block(rng, net, rng.randint(net.prefixlen + 1, min(30, net.prefixlen + 9)))
                chain.append(net)
            out.extend(str(n) for n in chain)
    return sorted(set(out), key=out.index), zones


def _port_specs(rng: random.Random) -> list[tuple[str, Any]]:
    """(protocol, ports) shapes shared by several rules so rules overlap."""
    specs: list[tuple[str, Any]] = []
    for _ in range(rng.randint(2, 4)):
        kind = rng.random()
        if kind < 0.35:
            port = rng.choice(TCP_PORTS)
            specs.append((rng.choice(["tcp", "tcp", "any"]), [port, port]))
        elif kind < 0.5:
            port = rng.choice(UDP_PORTS)
            specs.append((rng.choice(["udp", "udp", "any"]), [port, port]))
        elif kind < 0.75:
            lo = rng.choice(RANGE_STARTS)
            hi = min(65535, lo + rng.choice(RANGE_WIDTHS) - 1)
            specs.append((rng.choice(["tcp", "udp", "any"]), [lo, hi]))
        elif kind < 0.9:
            lo = rng.randint(1025, 60000)
            specs.append((rng.choice(["tcp", "udp", "any"]), [lo, lo + rng.randint(2, 600)]))
        else:
            specs.append((rng.choice(["tcp", "udp", "any"]), "any"))
    return specs


def _rules(rng: random.Random, blocks: list[str], specs: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    rules = []
    for no in range(1, rng.randint(3, 12) + 1):
        if rng.random() < 0.8:
            protocol, ports = rng.choice(specs)
        else:
            protocol, ports = (
                rng.choice(["tcp", "udp", "any"]),
                rng.choice(["any", [rng.choice(TCP_PORTS)] * 2]),
            )
        source = "any" if rng.random() < 0.12 else rng.choice(blocks)
        action = "allow" if rng.random() < 0.5 else "deny"
        ports = ports if ports == "any" else list(ports)
        rules.append({"no": no, "action": action, "protocol": protocol, "source": source, "ports": ports})
    return rules


def _ip_ok(ip: int) -> bool:
    return 0 < ip % 256 < 255


def _candidate(
    rng: random.Random, rules: list[dict[str, Any]], zones: list[tuple[str, int]]
) -> dict[str, Any] | None:
    sourced = [r for r in rules if r["source"] != "any"]
    if sourced and rng.random() < 0.85:
        net = ipaddress.IPv4Network(rng.choice(sourced)["source"])
        first, last = int(net.network_address), int(net.broadcast_address)
        mode = rng.random()
        if mode < 0.55:
            ip = rng.randint(first, last)
        elif mode < 0.7:
            ip = rng.choice([first, last, first + 1, last - 1])
        else:
            ip = rng.choice([first - 1, last + 1, first - rng.randint(2, 300), last + rng.randint(2, 300)])
    else:
        base, bits = rng.choice(zones if rng.random() < 0.6 else list(ZONES))
        zone = ipaddress.IPv4Network(f"{base}/{bits}")
        ip = rng.randint(int(zone.network_address), int(zone.broadcast_address))
    if not _ip_ok(ip) or not 0 < ip < 2**32:
        return None
    ported = [r for r in rules if r["ports"] != "any"]
    if ported and rng.random() < 0.85:
        rule = rng.choice(ported)
        lo, hi = rule["ports"]
        mode = rng.random()
        if mode < 0.35:
            port = rng.choice([lo, hi])
        elif mode < 0.55:
            port = rng.randint(lo, hi)
        else:
            port = rng.choice([lo - 1, hi + 1, lo, hi, rng.randint(lo, hi)])
        protocol = rule["protocol"] if rule["protocol"] != "any" else rng.choice(["tcp", "udp"])
        if rng.random() < 0.12:
            protocol = "udp" if protocol == "tcp" else "tcp"
    else:
        protocol = rng.choice(["tcp", "tcp", "udp"])
        port = rng.choice(TCP_PORTS if protocol == "tcp" else UDP_PORTS)
    if not 1 <= port <= 65535:
        return None
    return {"source": str(ipaddress.IPv4Address(ip)), "protocol": protocol, "port": port}


class _Retry(Exception):
    """The rule draw cannot host the requested labels and traps; draw new rules."""


# --------------------------------------------------------------------------------------------
# Rendering vocabulary (solve never reads it)
# --------------------------------------------------------------------------------------------

THEMES: dict[str, dict[str, Any]] = {
    "firewall": {
        "orgs": ["Réseau Boréalis", "Hydro-Nordet", "Clinique Mont-Orford", "Papeterie Rivière-Ouelle"],
        "doc": "perimeter firewall ruleset",
        "device": ["fw-rimouski-01", "fw-gaspe-edge", "fw-sagnay-a", "fw-matane-2"],
        "verbs": {"allow": "ACCEPT", "deny": "DROP"},
        "subject": "connection",
    },
    "acl": {
        "orgs": ["Coop Télécom Kamouraska", "Transports Lac-Brome", "Cégep des Hauts-Bois", "Fret Côte-Nord"],
        "doc": "router access control list",
        "device": ["rtr-levis-core", "rtr-chibougamau-1", "rtr-baie-comeau", "rtr-val-joli"],
        "verbs": {"allow": "permit", "deny": "deny"},
        "subject": "flow",
    },
    "policy": {
        "orgs": [
            "Banque Riviera-Nord",
            "Caisse du Mont-Valin",
            "Assurances Anse-aux-Pins",
            "Ville de Lac-aux-Hérons",
        ],
        "doc": "service network access policy",
        "device": ["api-gw-portneuf", "svc-mesh-charlevoix", "gw-tadoussac-prod", "edge-proxy-sorel"],
        "verbs": {"allow": "Allow", "deny": "Deny"},
        "subject": "request",
    },
}

SEMANTICS_TEXT = {
    "first_match": [
        "Rules are evaluated from the top in rule-number order; the first rule that matches a {s} decides "
        "it and every later rule is ignored.",
        "Evaluation is first match: walk the rules in order and apply the action of the earliest matching "
        "rule; nothing after it is consulted.",
        "Order matters: the lowest-numbered rule that matches a {s} sets its action, even if later rules "
        "are more specific.",
    ],
    "deny_overrides": [
        "Every rule is evaluated, in no particular order. If any matching rule denies a {s}, it is denied; "
        "otherwise, if any matching rule allows it, it is allowed.",
        "Deny overrides allow: a {s} is allowed only if at least one rule allows it and no matching rule "
        "denies it. Rule order and specificity do not matter.",
        "All matching rules are combined, and a single matching deny wins over any number of matching "
        "allows, whatever the rule order.",
    ],
    "most_specific": [
        "The matching rule with the longest source prefix (the most specific CIDR) decides a {s}, whatever "
        "the rule order. A source of any counts as /0. If equally specific matching rules disagree, deny wins.",
        "Most specific source wins: among the rules that match, the one whose source block has the "
        "largest prefix length applies (any = /0); rule order is irrelevant; a tie between allow and deny "
        "at the same prefix length is a deny.",
        "Specificity decides, not order: compare the prefix lengths of the matching rules' source blocks "
        "and apply the longest one (any is /0). Equal-length matches that conflict resolve to deny.",
    ],
}

MATCH_TEXT = (
    "A rule matches a {s} when all three hold: the protocol matches (any covers TCP and UDP), the source "
    "IP lies inside the rule's source CIDR block (any covers every address), and the destination port is "
    "inside the rule's port range (any covers every port). A range a{sep}b includes both a and b."
)

LABEL_STYLES = ("R{k}", "REQ-{k:02d}", "flow-{k}", "C{k}", "attempt {k}")
COMMENTS = (
    "legacy, review Q3",
    "ticket NET-4127",
    "added by on-call",
    "vendor VPN",
    "monitoring",
    "backup window",
    "temp, remove after migration",
    "per audit 2026-04",
)


class AccessRulesGenerator(Generator):
    spec = FamilySpec(
        code="G10",
        name="access_rules",
        version=1,
        domain="core_skills",
        title="Firewall and access-policy evaluation over CIDR blocks and port ranges",
        skills=("rule_precedence", "cidr_matching", "port_ranges"),
        default_count=150,
    )

    # ---- sampling -----------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        semantics = SEMANTICS[balanced_slot(name, index, 3, salt="semantics")]
        pattern = PATTERNS[balanced_slot(name, index, len(PATTERNS), salt="pattern")]
        labels = [balanced_slot(name, index, 2, salt=f"allowed{k}") == 0 for k in range(MAX_REQUESTS)]
        n_requests = rng.randint(1, MAX_REQUESTS)
        labels = labels[:n_requests]
        theme = rng.choice(sorted(THEMES))
        for _ in range(400):
            try:
                world = self._build(rng, semantics, pattern, labels, theme)
            except _Retry:
                continue
            return world
        raise RuntimeError(f"access_rules: could not build world {index} ({pattern}, {semantics})")

    def _build(
        self, rng: random.Random, semantics: str, pattern: str, labels: list[bool], theme: str
    ) -> dict[str, Any]:
        blocks, zones = _blocks(rng)
        rules = _rules(rng, blocks, _port_specs(rng))
        default = "deny" if rng.random() < 0.7 else "allow"
        world: dict[str, Any] = {
            "theme": theme,
            "semantics": semantics,
            "default": default,
            "rules": rules,
            "requests": [],
            "surface": {"seed": rng.randrange(10**9)},
        }
        pool: dict[tuple[str, str, int], tuple[dict[str, Any], bool, set[str]]] = {}
        for _ in range(300):
            cand = _candidate(rng, rules, zones)
            if cand is None:
                continue
            key = (cand["source"], cand["protocol"], cand["port"])
            if key not in pool:
                pool[key] = (cand, decide(rules, default, semantics, cand), request_traps(world, cand))

        n = len(labels)
        wanted: dict[int, set[str]] = {}
        # Under deny_overrides an allowed request matches only allow rules (or none), so every
        # semantics agrees on it: the semantics trap can only sit on a denied request.
        flip_ok = [k for k in range(n) if semantics != "deny_overrides" or not labels[k]]
        if pattern in ("semantics", "combo") and flip_ok:
            wanted[rng.choice(flip_ok)] = {"semantics_flip"}
        if pattern in MATCH_TRAPS:
            wanted[rng.randrange(n)] = {pattern}
        elif pattern == "combo":
            rest = [k for k in range(n) if k not in wanted]
            wanted.setdefault(rng.choice(rest) if rest else rng.randrange(n), set()).add(
                rng.choice(MATCH_TRAPS)
            )
        forbid_semantics = pattern in MATCH_TRAPS

        used: set[tuple[str, str, int]] = set()
        chosen: list[dict[str, Any]] = []
        entries = list(pool.items())
        for k, label in enumerate(labels):
            need = wanted.get(k)
            fits = [(key, c, t) for key, (c, ans, t) in entries if ans == label and key not in used]
            if forbid_semantics:
                fits = [x for x in fits if "semantics_flip" not in x[2]]
            if need is not None:
                options = [x for x in fits if need <= x[2]]
            elif pattern == "control":
                options = [x for x in fits if not x[2]]
            else:
                options = [x for x in fits if not x[2]] or fits
            if not options:
                raise _Retry
            # prefer requests that touch at least one rule, so the rules matter
            touching = [x for x in options if matching_rules(world, x[1])]
            key, cand, _ = rng.choice(touching if touching and rng.random() < 0.85 else options)
            used.add(key)
            chosen.append({"qid": f"allowed_{k + 1}", **cand})
        world["requests"] = chosen
        return world

    # ---- gold ---------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return {
            req["qid"]: decide(world["rules"], world["default"], world["semantics"], req)
            for req in world["requests"]
        }

    def explain(self, world: dict[str, Any]) -> str | None:
        gold = self.solve(world)
        parts = []
        for req in world["requests"]:
            hit = [r["no"] for r in matching_rules(world, req)]
            where = f"rules {hit}" if hit else "no rule (default)"
            verdict = "allowed" if gold[req["qid"]] else "denied"
            parts.append(
                f"{req['qid']} {req['source']} {req['protocol']}/{req['port']} matches {where} -> {verdict}"
            )
        fired = fired_traps(world, "stress")
        tail = f"; stress traps: {', '.join(fired)}" if fired else "; no trap fires (control)"
        return f"{world['semantics']} semantics, default {world['default']}: " + "; ".join(parts) + tail

    # ---- rendering ----------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        theme = THEMES[world["theme"]]
        shared = random.Random(world["surface"]["seed"])  # identical across regimes
        org = shared.choice(theme["orgs"])
        device = shared.choice(theme["device"])
        label_style = shared.choice(LABEL_STYLES)
        q_style = shared.randrange(3)
        subject = theme["subject"]
        verbs = theme["verbs"]
        fair = regime == "fair"

        fmt: Format = rng.choice(["prose", "json", "table", "log"])
        sep = "-" if fair else rng.choice(["-", ":"])
        any_src = "any" if fair else rng.choice(["any", "0.0.0.0/0"])
        any_proto = "any" if fair else rng.choice(["any", "all", "*"])
        upper = rng.random() < 0.5

        def label(k: int) -> str:
            return label_style.format(k=k)

        def proto(p: str) -> str:
            if p == "any":
                return any_proto
            return p.upper() if upper else p

        def ports(p: Any) -> str:
            if p == "any":
                return "any"
            lo, hi = p
            return str(lo) if lo == hi else f"{lo}{sep}{hi}"

        def src(s: str) -> str:
            return any_src if s == "any" else s

        sem_text = rng.choice(SEMANTICS_TEXT[world["semantics"]]).format(s=subject)
        match_text = MATCH_TEXT.format(s=subject, sep=sep)
        if any_src != "any" or any_proto != "any":
            match_text += f" A source of {any_src} and a protocol of {any_proto} are wildcards."
        verb_text = (
            f"{verbs['allow']} means the {subject} is allowed; {verbs['deny']} means it is denied."
            f" A {subject} that matches no rule is {'allowed' if world['default'] == 'allow' else 'denied'}"
            f" (default {verbs[world['default']]})."
        )
        title = f"{org}: {theme['doc']} on {device}"

        facts: dict[int, str] = {}
        if fair:
            for k, req in enumerate(world["requests"], start=1):
                hit = matching_rules(world, req)
                if not hit:
                    facts[k] = "matches no rule"
                else:
                    items = [f"{r['no']} (/{prefix_len(r['source'])})" for r in hit]
                    joined = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
                    facts[k] = f"matches rule{'s' if len(hit) > 1 else ''} {joined}"
        fact_note = (
            "Precomputed matches list, for each request, every rule whose protocol, source block and port "
            "range all match it, with that rule's source prefix length (any = /0)."
        )

        noise = [(rng.randint(0, 48000), rng.choice(COMMENTS)) for _ in world["rules"]]
        state: str | dict[str, Any]
        if fmt == "json":
            rule_objs = []
            for r, (hits, comment) in zip(world["rules"], noise, strict=True):
                obj: dict[str, Any] = {
                    "rule": r["no"],
                    "action": verbs[r["action"]],
                    "protocol": proto(r["protocol"]),
                    "source": src(r["source"]),
                    "dest_port": ports(r["ports"]),
                }
                if not fair:
                    obj["hit_count"] = hits
                    if rng.random() < 0.4:
                        obj["comment"] = comment
                rule_objs.append(obj)
            reqs = []
            for k, req in enumerate(world["requests"], start=1):
                item: dict[str, Any] = {
                    "id": label(k),
                    "source_ip": req["source"],
                    "protocol": proto(req["protocol"]),
                    "dest_port": req["port"],
                }
                if fair:
                    item["precomputed_matches"] = facts[k]
                reqs.append(item)
            state = {
                "policy": {
                    "title": title,
                    "evaluation": sem_text,
                    "matching": match_text,
                    "actions": verb_text,
                    "rules": rule_objs,
                },
                "requests": reqs,
            }
            if fair:
                state["policy"]["note"] = fact_note
        else:
            lines = [title, "", sem_text, match_text, verb_text, ""]
            if fmt == "table":
                head = "| Rule | Action | Protocol | Source | Dest port |"
                lines += [
                    head + (" Hits |" if not fair else ""),
                    "|---|---|---|---|---|" + ("---|" if not fair else ""),
                ]
                for r, (hits, _) in zip(world["rules"], noise, strict=True):
                    row = (
                        f"| {r['no']} | {verbs[r['action']]} | {proto(r['protocol'])} | {src(r['source'])} | "
                        f"{ports(r['ports'])} |"
                    )
                    lines.append(row + (f" {hits} |" if not fair else ""))
            elif fmt == "log":
                lines.append(f"# running-config {device}")
                for r, (hits, comment) in zip(world["rules"], noise, strict=True):
                    line = (
                        f"rule {r['no']} {verbs[r['action']]} proto {proto(r['protocol'])} "
                        f"src {src(r['source'])} dport {ports(r['ports'])}"
                    )
                    if not fair:
                        line += f"  ! {comment}" if rng.random() < 0.4 else f"  ! hits={hits}"
                    lines.append(line)
            else:
                for r in world["rules"]:
                    p = r["ports"]
                    where = (
                        "any port" if p == "any" else f"port {p[0]}" if p[0] == p[1] else f"ports {ports(p)}"
                    )
                    origin = "any source" if r["source"] == "any" and any_src == "any" else src(r["source"])
                    lines.append(
                        f"Rule {r['no']}: {verbs[r['action']]} {proto(r['protocol'])} from {origin} to {where}."
                    )
            lines += ["", f"{subject.capitalize()}s to evaluate:"]
            if fair:
                lines.append(fact_note)
            if fmt == "table":
                lines += [
                    "| Id | Source IP | Protocol | Dest port |" + (" Precomputed matches |" if fair else "")
                ]
                lines.append("|---|---|---|---|" + ("---|" if fair else ""))
                for k, req in enumerate(world["requests"], start=1):
                    row = f"| {label(k)} | {req['source']} | {proto(req['protocol'])} | {req['port']} |"
                    lines.append(row + (f" {facts[k]} |" if fair else ""))
            elif fmt == "log":
                hour, minute = rng.randint(0, 22), rng.randint(0, 50)
                day = f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
                for k, req in enumerate(world["requests"], start=1):
                    sec = rng.randint(0, 59)
                    line = (
                        f"{day}T{hour:02d}:{minute + k:02d}:{sec:02d} {device} {label(k)} SRC={req['source']} "
                        f"PROTO={proto(req['protocol'])} DPT={req['port']}"
                    )
                    if not fair:
                        line += f" SPT={rng.randint(32768, 60999)} LEN={rng.choice([52, 60, 64, 1420])}"
                    lines.append(line + (f" | {facts[k]}" if fair else ""))
            else:
                for k, req in enumerate(world["requests"], start=1):
                    line = (
                        f"- {label(k)}: {proto(req['protocol'])} from {req['source']} to port {req['port']}"
                    )
                    lines.append(line + (f"; {facts[k]}." if fair else "."))
            state = "\n".join(lines)

        templates = (
            "Under the stated rules, is {subject} {label} allowed?",
            "Applying the evaluation rules given, is {label} allowed through?",
            "Is {subject} {label} ({source}, {proto} port {port}) allowed by the rules?",
        )
        questions: dict[str, Any] = {}
        for k, req in enumerate(world["requests"], start=1):
            text = templates[q_style].format(
                subject=subject,
                label=label(k),
                source=req["source"],
                proto=req["protocol"].upper(),
                port=req["port"],
            )
            questions[req["qid"]] = {
                "type": "noul",
                "instructions": text,
                "criteria": {"true": f"{label(k)} is allowed", "false": f"{label(k)} is denied"},
            }

        fired = fired_traps(world, regime)
        multi = any(len(matching_rules(world, req)) >= 2 for req in world["requests"])
        difficulty = (2 if multi else 1) if not fired else 3 if len(fired) == 1 else 4
        if not fair:
            difficulty = min(5, difficulty + 1)
        tags = [world["semantics"], f"default_{world['default']}"]
        if not fired:
            tags += [f"shape:{t}" for t in _shapes(world)]
        skills = [] if fair else ["cidr_arithmetic"]
        return Rendered(
            request={"state": state, "questions": questions},
            format=fmt,
            difficulty=difficulty,
            traps=fired,
            skills=skills,
            control=not fired,
            tags=tags,
        )


GENERATOR = AccessRulesGenerator()
