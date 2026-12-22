"""Data contracts shared by every module: cases, gold, metamorphic relations, run records.

A **case** is one SystemOne request with a known-correct answer per question. The case keeps
its ``request`` as the raw JSON dict exactly as written (so the hash, the bytes sent and the
stored case can never disagree) and validates it against :class:`Request` separately.

Models forbid unknown fields: a typo in a case file is a bug, not an extension. The full
human-readable spec is ``docs/CASE_FORMAT.md``; keep the two in step.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)

from s1bench.canon import request_hash, split_for_group

# --------------------------------------------------------------------------------------------
# Limits (Cloudflare-hosted Clef schema and TypeSafe's Jev docs)
# --------------------------------------------------------------------------------------------

QUESTION_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
CASE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_.~:-]{0,199}$")
MIN_QUESTIONS, MAX_QUESTIONS = 1, 64
MIN_CHOICE_OPTIONS, MAX_CHOICE_OPTIONS = 2, 255
MIN_SCORE_LEVELS, MAX_SCORE_LEVELS = 2, 10

# Vendor guidance that defines the "fair" regime (checked by the validator, not the model).
FAIR_MAX_TOKENS = 8192
FAIR_MAX_QUESTIONS = 10
FAIR_MAX_OPTIONS = 50

QuestionType = Literal["noul", "choice", "score"]
Regime = Literal["fair", "stress", "probe"]
Split = Literal["dev", "test"]
Domain = Literal[
    "transportation",
    "core_skills",
    "reasoning",
    "everyday",
    "ops_security",
    "routing_tools",
    "documents_policy",
    "language",
    "specialist",
    "probe",
]
Format = Literal["prose", "json", "messages", "log", "table", "email", "code", "mixed"]
TargetFamily = Literal["clef", "jev"]

# A gold or predicted answer: noul -> bool, choice -> option id, score -> level index.
Answer = StrictBool | StrictStr | StrictInt


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# --------------------------------------------------------------------------------------------
# Wire request (validation only; cases keep the raw dict)
# --------------------------------------------------------------------------------------------


def _nonempty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return True


class NoulQuestion(_Strict):
    type: Literal["noul"]
    instructions: Any
    criteria: dict[Literal["true", "false"], Any] | None = None


class ChoiceQuestion(_Strict):
    type: Literal["choice"]
    instructions: Any
    criteria: dict[str, Any]


class ScoreQuestion(_Strict):
    type: Literal["score"]
    instructions: Any
    criteria: list[Any]


Question = Annotated[NoulQuestion | ChoiceQuestion | ScoreQuestion, Field(discriminator="type")]


class Request(_Strict):
    """``POST /v1/systemone`` body minus ``model``. Text-only: no ``images`` in v1."""

    state: str | dict[str, Any] | list[Any]
    questions: dict[str, Question]

    @model_validator(mode="after")
    def _limits(self) -> Request:
        n = len(self.questions)
        if not MIN_QUESTIONS <= n <= MAX_QUESTIONS:
            raise ValueError(f"{n} questions; allowed {MIN_QUESTIONS}-{MAX_QUESTIONS}")
        for qid, question in self.questions.items():
            if not QUESTION_ID_RE.match(qid):
                raise ValueError(f"question id {qid!r} does not match {QUESTION_ID_RE.pattern}")
            if not _nonempty(question.instructions):
                raise ValueError(f"{qid}: instructions must be non-empty")
            if isinstance(question, ChoiceQuestion):
                k = len(question.criteria)
                if not MIN_CHOICE_OPTIONS <= k <= MAX_CHOICE_OPTIONS:
                    raise ValueError(f"{qid}: {k} options; allowed {MIN_CHOICE_OPTIONS}-{MAX_CHOICE_OPTIONS}")
                for option_id in question.criteria:
                    if not option_id.strip():
                        raise ValueError(f"{qid}: empty option id")
            elif isinstance(question, ScoreQuestion):
                k = len(question.criteria)
                if not MIN_SCORE_LEVELS <= k <= MAX_SCORE_LEVELS:
                    raise ValueError(f"{qid}: {k} levels; allowed {MIN_SCORE_LEVELS}-{MAX_SCORE_LEVELS}")
                rendered = [repr(level) for level in question.criteria]
                if len(set(rendered)) != k:
                    raise ValueError(f"{qid}: score levels must be distinct")
                if not all(_nonempty(level) for level in question.criteria):
                    raise ValueError(f"{qid}: score levels must be non-empty")
        return self


def option_ids(question: dict[str, Any]) -> list[str]:
    """Answer keys in written order: noul true/false, choice criteria keys, score "0".."n-1"."""
    qtype = question["type"]
    if qtype == "noul":
        return ["true", "false"]
    if qtype == "choice":
        return [str(key) for key in question["criteria"]]
    return [str(index) for index in range(len(question["criteria"]))]


def clef_option_order(question: dict[str, Any]) -> list[str]:
    """Option ids in the order Clef's encoder renders them (choice options sorted by id)."""
    ids = option_ids(question)
    return sorted(ids) if question["type"] == "choice" else ids


def answer_key(qtype: str, answer: bool | str | int) -> str:
    """The probability-map key for an answer: noul True -> "true", score 2 -> "2"."""
    if qtype == "noul":
        return "true" if answer is True else "false"
    return str(answer)


def answer_valid(question: dict[str, Any], answer: Any) -> bool:
    qtype = question["type"]
    if qtype == "noul":
        return isinstance(answer, bool)
    if qtype == "choice":
        return isinstance(answer, str) and answer in question["criteria"]
    return (
        isinstance(answer, int) and not isinstance(answer, bool) and 0 <= answer < len(question["criteria"])
    )


# --------------------------------------------------------------------------------------------
# Gold and constraints
# --------------------------------------------------------------------------------------------


class Gold(_Strict):
    answer: Answer
    tolerance: StrictInt | None = None  # score only, in levels; None means 0


class Atom(_Strict):
    """One side of a constraint. Exactly one of ``is``/``ge``/``le``; ``ge``/``le`` are score-only."""

    q: StrictStr
    is_: Answer | None = Field(default=None, alias="is")
    ge: StrictInt | None = None
    le: StrictInt | None = None

    @model_validator(mode="after")
    def _one(self) -> Atom:
        if sum(v is not None for v in (self.is_, self.ge, self.le)) != 1:
            raise ValueError("an atom needs exactly one of is/ge/le")
        return self

    def holds(self, qtype: str, answer: bool | str | int) -> bool:
        """Whether a decided answer satisfies the atom."""
        if self.is_ is not None:
            return answer == self.is_ and type(answer) is type(self.is_)
        assert isinstance(answer, int) and qtype == "score"
        if self.ge is not None:
            return answer >= self.ge
        assert self.le is not None
        return answer <= self.le

    def option_keys(self, question: dict[str, Any]) -> list[str]:
        """Probability-map keys whose mass makes the atom true (for soft checks)."""
        qtype = question["type"]
        if self.is_ is not None:
            return [answer_key(qtype, self.is_)]
        levels = range(len(question["criteria"]))
        if self.ge is not None:
            return [str(i) for i in levels if i >= self.ge]
        assert self.le is not None
        return [str(i) for i in levels if i <= self.le]


class Constraint(_Strict):
    """A logical rule between two questions of the same case.

    ``implies``: a -> b. ``equiv``: a <-> b. ``mutex``: not (a and b).
    ``"is": false`` on a noul expresses a complement pair.
    """

    kind: Literal["implies", "equiv", "mutex"]
    a: Atom
    b: Atom
    note: StrictStr | None = None

    def holds(self, a_true: bool, b_true: bool) -> bool:
        if self.kind == "implies":
            return (not a_true) or b_true
        if self.kind == "equiv":
            return a_true == b_true
        return not (a_true and b_true)


# --------------------------------------------------------------------------------------------
# Metadata, metamorphic relations, provenance, probes
# --------------------------------------------------------------------------------------------


class Meta(_Strict):
    domain: Domain
    category: StrictStr  # taxonomy code + slug: "G04_route_opt", "A19_everyday", "P_truncation"
    skills: list[StrictStr] = []
    traps: list[StrictStr] = []
    difficulty: Annotated[StrictInt, Field(ge=1, le=5)]
    format: Format
    lang: Annotated[StrictStr, Field(pattern=r"^[a-z]{2}(-[A-Z]{2})?$")] = "en"
    targets: list[TargetFamily] = ["clef", "jev"]
    control: StrictBool = False  # the plain reading is the right one (no trap fires)
    tags: list[StrictStr] = []  # free-form, e.g. "isomorph:gsm8k", "joint"


class Relation(_Strict):
    """How a variant's answer must relate to its base's answer (scored on predictions).

    * ``same``: the variant must make the same decision as the base (after ``option_map``).
    * ``change``: the base must answer ``from`` and the variant ``to``.
    * ``direction``: P(true) (noul), P(option) (choice) or the expected score (score) must move by
      at least ``min_delta`` in the direction of ``sign``.
    """

    q: StrictStr  # variant question id, or "*" for every question
    type: Literal["same", "change", "direction"]
    base_q: StrictStr | None = None  # base question id when the transform renamed it
    option_map: dict[str, str] | None = None  # base option id -> variant option id
    from_: Answer | None = Field(default=None, alias="from")
    to: Answer | None = None
    sign: Literal[-1, 1] | None = None
    option: StrictStr | None = None  # direction on a choice question
    min_delta: StrictFloat | StrictInt | None = None

    @model_validator(mode="after")
    def _shape(self) -> Relation:
        if self.type == "change":
            if self.from_ is None or self.to is None:
                raise ValueError("a change relation needs from and to")
            if self.q == "*":
                raise ValueError("a change relation names one question")
        elif self.type == "direction":
            if self.sign is None:
                raise ValueError("a direction relation needs sign")
            if self.q == "*":
                raise ValueError("a direction relation names one question")
        elif self.from_ is not None or self.to is not None or self.sign is not None:
            raise ValueError("a same relation takes no from/to/sign")
        return self


class Metamorphic(_Strict):
    group: StrictStr
    role: Literal["base", "variant"]
    base: StrictStr | None = None  # id of the base case (variants only)
    transform: StrictStr | None = None  # e.g. "contrast_edit", "fair_to_stress", "option_shuffle"
    relations: list[Relation] = []

    @model_validator(mode="after")
    def _role(self) -> Metamorphic:
        if self.role == "base" and (self.base or self.relations):
            raise ValueError("a base has no base id and no relations")
        if self.role == "variant" and not (self.base and self.transform):
            raise ValueError("a variant needs base and transform")
        return self


class Verdict(_Strict):
    by: StrictStr  # verifier label, e.g. "a19_b02-L0-operator"
    hash: StrictStr  # case hash the verifier was shown
    answers: dict[str, Answer]
    agree: StrictBool
    ambiguous: StrictBool
    note: StrictStr | None = None


class Verification(_Strict):
    protocol: StrictStr = "blind2/v1"
    revisions: StrictInt = 0
    status: Literal["accepted", "dropped", "pending"]
    verdicts: list[Verdict] = []


class Provenance(_Strict):
    source: Literal["generated", "authored", "twin", "probe", "fixture"]
    generator: StrictStr | None = None  # "<family>@<version>" or "transform:<name>@<version>"
    seed: StrictInt | None = None
    world: dict[str, Any] | None = None  # structured world a generated case was rendered from
    workflow: StrictStr | None = None
    brief: StrictStr | None = None
    author: StrictStr | None = None
    rationale: StrictStr | None = None
    evidence: list[StrictStr] = []  # spans quoted from the state
    verification: Verification | None = None
    created: StrictStr | None = None  # YYYY-MM-DD
    licence: StrictStr = "CC-BY-4.0"
    drop_reason: StrictStr | None = None  # set on cases/_dropped/ only
    notes: StrictStr | None = None


ProbeKind = Literal["contract", "determinism", "truncation", "max_shape", "structured", "unicode", "latency"]


class ProbeSpec(_Strict):
    kind: ProbeKind
    params: dict[str, Any] = {}


# --------------------------------------------------------------------------------------------
# Case
# --------------------------------------------------------------------------------------------

CASE_FIELD_ORDER = (
    "id",
    "hash",
    "split",
    "regime",
    "request",
    "gold",
    "gold_version",
    "constraints",
    "meta",
    "metamorphic",
    "provenance",
    "probe",
)


class Case(_Strict):
    id: Annotated[StrictStr, Field(pattern=CASE_ID_RE.pattern)]
    hash: StrictStr
    split: Split
    regime: Regime
    request: dict[str, Any]
    gold: dict[str, Gold]
    gold_version: StrictInt = 1
    constraints: list[Constraint] = []
    meta: Meta
    metamorphic: Metamorphic | None = None
    provenance: Provenance
    probe: ProbeSpec | None = None

    @property
    def group(self) -> str:
        return self.metamorphic.group if self.metamorphic else self.id

    @property
    def questions(self) -> dict[str, dict[str, Any]]:
        return self.request["questions"]

    @model_validator(mode="after")
    def _consistent(self) -> Case:
        try:
            Request.model_validate(self.request)
        except ValidationError as exc:
            raise ValueError(f"request: {exc.errors()[0]['msg']}") from exc
        expected = request_hash(self.request)
        if self.hash != expected:
            raise ValueError(f"hash {self.hash} does not match request ({expected})")
        if self.split != split_for_group(self.group):
            raise ValueError(f"split {self.split} does not match group {self.group!r}")
        if (self.regime == "probe") != (self.probe is not None):
            raise ValueError("regime 'probe' and a probe spec go together")
        questions = self.questions
        unknown = set(self.gold) - set(questions)
        if unknown:
            raise ValueError(f"gold for unknown questions {sorted(unknown)}")
        if self.regime != "probe" and set(self.gold) != set(questions):
            raise ValueError(f"gold missing for {sorted(set(questions) - set(self.gold))}")
        for qid, gold in self.gold.items():
            question = questions[qid]
            if not answer_valid(question, gold.answer):
                raise ValueError(f"{qid}: gold {gold.answer!r} is not a valid {question['type']} answer")
            if gold.tolerance is not None:
                if question["type"] != "score":
                    raise ValueError(f"{qid}: tolerance is score-only")
                if not 0 <= gold.tolerance <= len(question["criteria"]) - 2:
                    raise ValueError(f"{qid}: tolerance {gold.tolerance} out of range")
        for index, constraint in enumerate(self.constraints):
            atoms_true = []
            for atom in (constraint.a, constraint.b):
                if atom.q not in questions:
                    raise ValueError(f"constraint {index}: unknown question {atom.q!r}")
                question = questions[atom.q]
                if atom.is_ is not None and not answer_valid(question, atom.is_):
                    raise ValueError(f"constraint {index}: {atom.is_!r} is not a valid answer for {atom.q}")
                if (atom.ge is not None or atom.le is not None) and question["type"] != "score":
                    raise ValueError(f"constraint {index}: ge/le on non-score question {atom.q}")
                if atom.q in self.gold:
                    atoms_true.append(atom.holds(question["type"], self.gold[atom.q].answer))
            if len(atoms_true) == 2 and not constraint.holds(*atoms_true):
                raise ValueError(f"gold violates constraint {index} ({constraint.kind})")
        if self.metamorphic:
            for relation in self.metamorphic.relations:
                if relation.q != "*" and relation.q not in questions:
                    raise ValueError(f"relation names unknown question {relation.q!r}")
                if (
                    relation.type == "change"
                    and relation.q in self.gold
                    and relation.to != self.gold[relation.q].answer
                ):
                    raise ValueError(f"change relation on {relation.q}: to != own gold")
                if relation.type == "direction" and relation.q != "*":
                    qtype = questions[relation.q]["type"]
                    if qtype == "choice" and relation.option not in questions[relation.q]["criteria"]:
                        raise ValueError(f"direction relation on choice {relation.q} needs a valid option")
        return self

    def to_json_dict(self) -> dict[str, Any]:
        """Serialise in the canonical field order with the raw request untouched."""
        dumped = self.model_dump(mode="json", by_alias=True, exclude_none=True, exclude={"request"})
        out: dict[str, Any] = {}
        for name in CASE_FIELD_ORDER:
            if name == "request":
                out["request"] = self.request
            elif name in dumped:
                out[name] = dumped[name]
        return out


def build_case(
    *,
    id: str,
    request: dict[str, Any],
    gold: dict[str, Any],
    regime: Regime,
    meta: Meta | dict[str, Any],
    provenance: Provenance | dict[str, Any],
    constraints: list[Constraint] | list[dict[str, Any]] | None = None,
    metamorphic: Metamorphic | dict[str, Any] | None = None,
    probe: ProbeSpec | dict[str, Any] | None = None,
    gold_version: int = 1,
) -> Case:
    """Build a validated case, filling ``hash`` and ``split``.

    ``gold`` accepts the shorthand ``{"safe": False}`` as well as ``{"safe": {"answer": False}}``.
    """
    gold_models = {
        qid: Gold.model_validate(value if isinstance(value, dict) else {"answer": value})
        for qid, value in gold.items()
    }
    meta_model = meta if isinstance(meta, Meta) else Meta.model_validate(meta)
    meta_m = (
        metamorphic
        if (metamorphic is None or isinstance(metamorphic, Metamorphic))
        else Metamorphic.model_validate(metamorphic)
    )
    group = meta_m.group if meta_m else id
    return Case(
        id=id,
        hash=request_hash(request),
        split=split_for_group(group),
        regime=regime,
        request=request,
        gold=gold_models,
        gold_version=gold_version,
        constraints=[
            c if isinstance(c, Constraint) else Constraint.model_validate(c) for c in constraints or []
        ],
        meta=meta_model,
        metamorphic=meta_m,
        provenance=provenance
        if isinstance(provenance, Provenance)
        else Provenance.model_validate(provenance),
        probe=probe if (probe is None or isinstance(probe, ProbeSpec)) else ProbeSpec.model_validate(probe),
    )


# --------------------------------------------------------------------------------------------
# Targets, suites and run records
# --------------------------------------------------------------------------------------------


class TargetProfile(_Strict):
    """One entry of ``targets.toml``. Secrets are referenced by environment-variable name only."""

    name: StrictStr
    kind: Literal["systemone", "mock", "replay"]
    family: Literal["clef", "jev", "mock"]
    model: StrictStr
    url: StrictStr | None = None
    api_key_env: StrictStr | None = None
    concurrency: StrictInt = 8
    rpm: StrictInt | None = None  # request-rate ceiling (token bucket)
    input_tpm: StrictInt | None = None  # input-token-rate ceiling (token bucket)
    timeout_s: float = 120.0
    connect_timeout_s: float = 10.0
    max_attempts: StrictInt = 5
    backoff_base_s: float = 1.0
    backoff_cap_s: float = 60.0
    usd_per_mtok_input: float = 0.0
    spend_cap_usd: float | None = None
    max_input_tokens: StrictInt | None = None
    mock: StrictStr | None = None  # mock kind: oracle, uniform, random, noisy(0.8), ...
    replay_run: StrictStr | None = None  # run directory served back by kind="replay"
    headers: dict[str, str] = {}  # extra non-secret headers


class SuiteEntry(_Strict):
    id: StrictStr
    hash: StrictStr
    file: StrictStr  # case file, relative to the repo root


class SuiteManifest(_Strict):
    """A frozen list of (case id, hash). Runs pin to it; a case edited since is ``stale_case``."""

    name: StrictStr
    created: StrictStr
    description: StrictStr = ""
    entries: list[SuiteEntry]
    fingerprint: StrictStr  # sha256 over the sorted "id hash" lines


ErrorClass = Literal[
    "ok",
    "rejected_400",
    "rejected_422",
    "auth_401",
    "unexpected_status",
    "exhausted_429",
    "exhausted_529",
    "exhausted_5xx",
    "timeout_connect",
    "timeout_read",
    "transport",
    "bad_json",
    "stale_case",
    "spend_cap",
]

ContractCode = Literal[
    "contract_missing_answer",  # a question in the request has no answer
    "contract_extra_answer",  # an answer for a question the request did not ask
    "contract_wrong_type",  # answer type differs from the question type, or a field is missing
    "contract_bad_probability",  # a probability or p(true) is not a finite number in [0, 1]
    "contract_prob_keys",  # probability keys differ from the options or levels
    "contract_prob_sum",  # probabilities do not sum to 1 within rounding tolerance
    "contract_choice_not_option",  # choice is not one of the options
    "contract_choice_not_argmax",  # choice is not the highest-probability option
    "contract_score_mismatch",  # score differs from sum(i * p_i) beyond rounding tolerance
    "contract_legend_mismatch",  # legend does not map levels back to the criteria
    "contract_confidence_range",  # confidence missing or outside [0, 1]
    "contract_model_echo",  # the echoed model changed during a run
    "contract_usage",  # usage missing or not non-negative integers
]


class ContractViolation(_Strict):
    code: ContractCode
    qid: StrictStr | None = None  # None for case- or run-level violations
    detail: StrictStr = ""


class AttemptRecord(_Strict):
    run_id: StrictStr
    case_id: StrictStr
    repeat: StrictInt
    attempt: StrictInt  # 1-based
    at: StrictStr  # ISO-8601 UTC
    http_status: StrictInt | None = None
    outcome: StrictStr  # an ErrorClass, or "retry"
    latency_ms: float | None = None
    retry_after_s: float | None = None
    wait_s: float | None = None  # backoff slept before the next attempt
    error: StrictStr | None = None  # scrubbed of secrets


class ResultRecord(_Strict):
    """One final record per work unit (case, hash, repeat) in ``runs/<id>/results.jsonl``."""

    run_id: StrictStr
    target: StrictStr
    case_id: StrictStr
    case_hash: StrictStr
    repeat: StrictInt
    status: ErrorClass
    http_status: StrictInt | None = None
    response: Any = None  # parsed response body, exactly as received
    response_sha256: StrictStr | None = None  # of the raw response bytes
    usage: dict[str, Any] | None = None
    model_echo: StrictStr | None = None
    contract: list[ContractViolation] = []
    latency_ms: float | None = None
    queue_wait_ms: float | None = None
    attempts: StrictInt = 0
    started_at: StrictStr
    finished_at: StrictStr
    error: StrictStr | None = None


class RunManifest(_Strict):
    run_id: StrictStr
    created: StrictStr
    target: dict[str, Any]  # the TargetProfile (no secret values exist in it)
    suite: StrictStr
    suite_fingerprint: StrictStr
    repeats: StrictInt = 1
    seed: StrictInt = 0
    concurrency: StrictInt
    harness_version: StrictStr
    harness_git_sha: StrictStr | None = None
    tokenizer_sha256: StrictStr | None = None
    n_units: StrictInt
    excluded: list[dict[str, str]] = []  # {"id": ..., "reason": ...}
    dry_run: StrictBool = False
    notes: StrictStr | None = None
