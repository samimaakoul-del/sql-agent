"""Point d'entrée de l'API.

Lancer en local :  uvicorn sql_agent.api.main:app --reload
Documentation auto : http://localhost:8000/docs
"""

import re
from collections.abc import Iterator
from dataclasses import asdict
from typing import Annotated, Any, Literal

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from sql_agent import __version__
from sql_agent.analyzer import AnalysisError, analyze
from sql_agent.analyzer.explain import table_info
from sql_agent.analyzer.rules import confirmed_cause, relations
from sql_agent.collector import fetch_slow_queries
from sql_agent.collector.slow_queries import OrderBy
from sql_agent.db import connect
from sql_agent.guardrails import GuardrailError, check_query, log_event, read_events
from sql_agent.health import check_database, check_llm
from sql_agent.llm import LLMError, advise, rules_explanation
from sql_agent.validator import InvalidIndexError, ValidationResult, evaluate, parse_index_ddl

app = FastAPI(
    title="SQL Agent",
    description="Repère, explique et corrige les requêtes SQL lentes – sans modifier la base.",
    version=__version__,
)


def get_connection() -> Iterator[psycopg.Connection[tuple[object, ...]]]:
    """Une connexion lecture seule par requête HTTP. Base injoignable -> 503 clair."""
    try:
        conn = connect()
    except psycopg.OperationalError as exc:
        raise HTTPException(
            status_code=503,
            detail="Base de données injoignable. Vérifiez que le service « db » est démarré.",
        ) from exc
    try:
        yield conn
    finally:
        conn.close()


Connection = Annotated[psycopg.Connection[tuple[object, ...]], Depends(get_connection)]


class SlowQueryOut(BaseModel):
    queryid: int
    query: str
    calls: int
    total_ms: float
    mean_ms: float
    rows: int
    share_pct: float


@app.exception_handler(psycopg.errors.QueryCanceled)
def _timeout(request: Request, exc: psycopg.errors.QueryCanceled) -> JSONResponse:
    """Délai de 30 s dépassé (statement_timeout) : on abandonne proprement."""
    return JSONResponse(
        status_code=504,
        content={
            "detail": "La base n'a pas répondu dans le délai de 30 s : opération abandonnée, "
            "rien n'a été modifié. Réessayez plus tard ou simplifiez la requête."
        },
    )


@app.exception_handler(psycopg.OperationalError)
def _db_lost(request: Request, exc: psycopg.OperationalError) -> JSONResponse:
    """Connexion perdue en cours de route (base arrêtée, réseau coupé)."""
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Connexion à la base perdue pendant l'opération. "
            "Vérifiez que le service « db » est démarré, puis réessayez."
        },
    )


@app.get("/health")
def health() -> dict[str, str]:
    """Vérifie que l'API répond (utilisé par Docker et la CI)."""
    return {"status": "ok", "version": __version__}


class ComponentOut(BaseModel):
    ok: bool
    detail: str


class StatusOut(BaseModel):
    mode: str  # « complet », « dégradé » ou « indisponible »
    version: str
    database: ComponentOut
    llm: ComponentOut


@app.get("/status", response_model=StatusOut)
def status() -> StatusOut:
    """État de chaque composant, pour savoir ce qui marche encore (scénarios dégradés).

    Répond toujours 200 : c'est l'API qui décrit la panne, elle n'est pas elle-même en panne.
    - base KO -> « indisponible » : rien ne peut être analysé ;
    - LLM KO  -> « dégradé » : règles + HypoPG fonctionnent, sans explication par le LLM.
    """
    db = check_database()
    llm = check_llm()
    mode = "indisponible" if not db.ok else ("complet" if llm.ok else "dégradé")
    return StatusOut(
        mode=mode,
        version=__version__,
        database=ComponentOut(**asdict(db)),
        llm=ComponentOut(**asdict(llm)),
    )


@app.get("/slow-queries", response_model=list[SlowQueryOut])
def slow_queries(
    conn: Connection,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    order_by: OrderBy = "total",
    min_calls: Annotated[int, Query(ge=1)] = 1,
) -> list[SlowQueryOut]:
    """F1 – Top des requêtes les plus coûteuses (pg_stat_statements).

    - `order_by=total` : coût cumulé (charge sur le serveur)
    - `order_by=mean` : coût par appel (ressenti utilisateur)
    """
    try:
        found = fetch_slow_queries(conn, limit=limit, order_by=order_by, min_calls=min_calls)
    except psycopg.errors.UndefinedTable as exc:
        raise HTTPException(
            status_code=503,
            detail="Extension pg_stat_statements absente de la base.",
        ) from exc
    return [SlowQueryOut(**asdict(q)) for q in found]


class AnalyzeIn(BaseModel):
    sql: str


class FindingOut(BaseModel):
    rule: str
    table: str | None
    message: str
    candidate: str | None
    candidate_ddl: str | None


class DiagnosisOut(BaseModel):
    query: str
    analyzed_query: str
    total_cost: float
    primary_cause: str | None
    findings: list[FindingOut]
    candidates: list[str]
    candidates_ddl: list[str]
    rewrite_hint: str | None
    rewritten_query: str | None
    plan: dict[str, Any]


def _guard(action: str, sql: str) -> str:
    """F6 - Filtre la requête avant tout contact avec la base, et journalise le refus."""
    try:
        return check_query(sql)
    except GuardrailError as exc:
        log_event(action, sql, "refusée", str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/analyze", response_model=DiagnosisOut)
def analyze_query(body: AnalyzeIn, conn: Connection) -> DiagnosisOut:
    """F2 – Lit le plan EXPLAIN (sans exécuter la requête) et diagnostique le problème.

    Accepte une requête avec ses valeurs, ou normalisée ($1, $2…) depuis /slow-queries.
    Les index renvoyés sont des **propositions** : rien n'est créé.
    """
    sql = _guard("analyse", body.sql)
    try:
        d = analyze(conn, sql)
    except AnalysisError as exc:
        log_event("analyse", sql, "refusée", str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    log_event("analyse", sql, "acceptée", f"cause : {d.primary_cause or 'aucune'}")
    return DiagnosisOut(
        query=d.query,
        analyzed_query=d.analyzed_query,
        total_cost=d.total_cost,
        primary_cause=d.primary_cause,
        findings=[
            FindingOut(
                rule=f.rule,
                table=f.table,
                message=f.message,
                candidate=str(f.candidate) if f.candidate else None,
                candidate_ddl=f.candidate.ddl() if f.candidate else None,
            )
            for f in d.findings
        ],
        candidates=[str(c) for c in d.candidates],
        candidates_ddl=[c.ddl() for c in d.candidates],
        rewrite_hint=d.rewrite_hint,
        rewritten_query=d.rewritten_query,
        plan=d.plan,
    )


class ValidateIn(BaseModel):
    sql: str
    # Index à tester (ex. proposés par le LLM). Absent : ceux trouvés par l'analyseur.
    indexes: list[str] | None = None


class IndexEvaluationOut(BaseModel):
    index: str
    ddl: str
    cost_after: float
    gain_pct: float
    used: bool
    size_mb: float


class ValidationOut(BaseModel):
    query: str
    cost_before: float
    combined_cost_after: float | None
    combined_gain_pct: float | None
    min_gain_pct: float
    evaluations: list[IndexEvaluationOut]
    accepted: list[str]
    accepted_size_mb: float


class RejectedIndexOut(BaseModel):
    ddl: str
    reason: str


class ValidateOut(BaseModel):
    primary_cause: str | None
    original: ValidationOut
    rewritten: ValidationOut | None
    rejected_indexes: list[RejectedIndexOut]
    recommendation: str


def _mb(size_bytes: int) -> float:
    return round(size_bytes / 1_000_000, 1)


def _validation_out(r: ValidationResult) -> ValidationOut:
    return ValidationOut(
        query=r.query,
        cost_before=r.cost_before,
        combined_cost_after=r.combined_cost_after,
        combined_gain_pct=r.combined_gain_pct,
        min_gain_pct=r.min_gain_pct,
        evaluations=[
            IndexEvaluationOut(
                index=str(e.candidate),
                ddl=e.candidate.ddl(),
                cost_after=e.cost_after,
                gain_pct=e.gain_pct,
                used=e.used,
                size_mb=_mb(e.size_bytes),
            )
            for e in r.evaluations
        ],
        accepted=[c.ddl() for c in r.accepted],
        accepted_size_mb=_mb(r.accepted_size_bytes),
    )


def _recommendation(original: ValidationResult, rewritten: ValidationResult | None) -> str:
    best = original
    if rewritten and (rewritten.combined_gain_pct or 0) > (original.combined_gain_pct or 0):
        best = rewritten
    if not best.accepted:
        if not best.evaluations:
            return "Aucun index classique ne peut aider cette requête."
        return (
            f"Aucun index testé n'apporte au moins {best.min_gain_pct:.0f} % de gain : "
            "ne rien créer."
        )
    prefix = "Réécrire la requête, puis créer : " if best is rewritten else "Créer : "
    return (
        f"{prefix}{' ; '.join(c.ddl() for c in best.accepted)} "
        f"(gain estimé {best.combined_gain_pct:.1f} %, ~{_mb(best.accepted_size_bytes)} Mo). "
        "À faire valider par un humain avant toute création."
    )


@app.post("/validate", response_model=ValidateOut)
def validate_indexes(body: ValidateIn, conn: Connection) -> ValidateOut:
    """F5 – Teste les index proposés avec HypoPG (index hypothétiques) : **rien n'est créé**.

    Compare le coût estimé avant / après ; un index n'est retenu que si le gain
    atteint 30 %. Si la requête peut être réécrite, la version réécrite est testée aussi.
    """
    sql = _guard("validation", body.sql)
    try:
        d = analyze(conn, sql)
        rejected: list[RejectedIndexOut] = []
        if body.indexes is None:
            candidates = d.candidates
        else:
            tables = table_info(conn, set(relations(d.plan).values()))
            candidates = []
            for ddl in body.indexes:
                try:
                    candidates.append(parse_index_ddl(ddl, tables))
                except InvalidIndexError as exc:
                    rejected.append(RejectedIndexOut(ddl=ddl, reason=str(exc)))
        original = evaluate(conn, d.analyzed_query, candidates)
        rewritten = evaluate(conn, d.rewritten_query, candidates) if d.rewritten_query else None
    except AnalysisError as exc:
        log_event("validation", sql, "refusée", str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    for r in rejected:
        log_event("index refusé", r.ddl, "refusée", r.reason)
    recommendation = _recommendation(original, rewritten)
    log_event("validation", sql, "acceptée", recommendation)
    measured = original.accepted or (rewritten.accepted if rewritten else [])
    return ValidateOut(
        primary_cause=confirmed_cause(d.primary_cause, bool(measured)),
        original=_validation_out(original),
        rewritten=_validation_out(rewritten) if rewritten else None,
        rejected_indexes=rejected,
        recommendation=recommendation,
    )


class ExplainOut(BaseModel):
    primary_cause: str | None
    explanation: str
    source: str  # « llm » ou « règles » (mode dégradé)
    llm_model: str | None
    llm_seconds: float | None
    llm_message: str | None  # pourquoi le LLM n'a pas été utilisé
    proposed_indexes: list[str]  # index proposés par le LLM (ou par les règles si mode dégradé)
    rejected_indexes: list[RejectedIndexOut]  # propositions du LLM refusées par le contrôle
    rewrite: str | None  # réécriture proposée : montrée, jamais exécutée
    validation: ValidationOut
    recommendation: str


@app.post("/explain", response_model=ExplainOut)
def explain_query(body: AnalyzeIn, conn: Connection) -> ExplainOut:
    """F3/F4 – Le LLM explique la cause et propose des index ; HypoPG les mesure.

    - Les règles décident d'abord : si elles ne voient aucun problème, le LLM n'est pas
      sollicité (il inventerait un problème, et on gagne 15 à 30 s).
    - Si le LLM est coupé ou répond mal (une nouvelle tentative), on garde le diagnostic
      par règles : la réponse reste utile, `source` vaut alors « règles ».
    """
    sql = _guard("explication", body.sql)
    try:
        d = analyze(conn, sql)
    except AnalysisError as exc:
        log_event("explication", sql, "refusée", str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    tables = table_info(conn, set(relations(d.plan).values()))

    rejected: list[RejectedIndexOut] = []
    try:
        if d.primary_cause is None:
            raise LLMError("Aucun problème détecté par les règles : le LLM n'est pas sollicité.")
        advice = advise(d, tables)
    except LLMError as exc:
        explanation, source, model, seconds = rules_explanation(d), "règles", None, None
        llm_message: str | None = str(exc)
        proposed = [c.ddl() for c in d.candidates]
        candidates = d.candidates
        rewrite = d.rewritten_query
    else:
        explanation, source = advice.explanation, "llm"
        model, seconds, llm_message = advice.model, advice.seconds, None
        proposed = advice.indexes
        candidates = []
        for ddl in advice.indexes:
            try:
                candidates.append(parse_index_ddl(ddl, tables))
            except InvalidIndexError as exc:
                rejected.append(RejectedIndexOut(ddl=ddl, reason=str(exc)))
                log_event("index refusé", ddl, "refusée", str(exc))
        # Les index des règles sont mesurés avec ceux du LLM : HypoPG garde ceux qui servent.
        candidates += [c for c in d.candidates if c not in candidates]
        rewrite = advice.rewrite

    # Mesure HypoPG sur la requête, et sur sa réécriture vérifiée par les règles s'il y en a une
    # (la réécriture du LLM est seulement montrée : rien ne garantit qu'elle soit équivalente).
    result = evaluate(conn, d.analyzed_query, candidates)
    rewritten = evaluate(conn, d.rewritten_query, candidates) if d.rewritten_query else None
    if rewritten and (rewritten.combined_gain_pct or 0) > (result.combined_gain_pct or 0):
        best = rewritten
    else:
        best = result
    recommendation = _recommendation(result, rewritten)
    log_event("explication", sql, "acceptée", f"source : {source} ; {recommendation}")
    return ExplainOut(
        primary_cause=confirmed_cause(d.primary_cause, bool(best.accepted)),
        explanation=explanation,
        source=source,
        llm_model=model,
        llm_seconds=seconds,
        llm_message=llm_message,
        proposed_indexes=proposed,
        rejected_indexes=rejected,
        rewrite=rewrite,
        validation=_validation_out(best),
        recommendation=recommendation,
    )


_CREATE_INDEX = re.compile(r"(?is)^\s*create\s+index\s+[^;]+$")


class DecisionIn(BaseModel):
    sql: str  # la requête analysée
    index: str  # l'ordre CREATE INDEX recommandé
    decision: Literal["approuvée", "rejetée"]
    comment: str = ""


class DecisionOut(BaseModel):
    message: str


@app.post("/decision", response_model=DecisionOut)
def record_decision(body: DecisionIn) -> DecisionOut:
    """F7 – Enregistre la décision humaine (Approuver / Rejeter) dans le journal d'audit.

    **Rien n'est exécuté dans la base**, même en cas d'approbation : l'agent est en lecture
    seule. L'index approuvé est transmis au DBA, qui le crée lui-même (hors heures de pointe).
    """
    if not _CREATE_INDEX.match(body.index):
        raise HTTPException(status_code=422, detail="Seul un ordre CREATE INDEX peut être décidé.")
    detail = body.index + (f" ; commentaire : {body.comment}" if body.comment.strip() else "")
    log_event("décision humaine", body.sql, body.decision, detail)
    if body.decision == "approuvée":
        message = (
            "Index approuvé et noté dans le journal. Il n'est pas créé par l'agent : "
            "transmettez l'ordre au DBA pour qu'il le crée."
        )
    else:
        message = "Index rejeté : la décision est notée dans le journal."
    return DecisionOut(message=message)


class AuditEventOut(BaseModel):
    date: str
    action: str
    decision: str
    sql: str
    detail: str


@app.get("/audit", response_model=list[AuditEventOut])
def audit(limit: Annotated[int, Query(ge=1, le=500)] = 50) -> list[AuditEventOut]:
    """F6 - Journal d'audit : les dernières actions de l'agent, la plus récente en premier."""
    return [AuditEventOut(**e) for e in read_events(limit)]
