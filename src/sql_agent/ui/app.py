"""Interface Streamlit (F7).

Lancer en local :  streamlit run src/sql_agent/ui/app.py

Parcours : top des requêtes coûteuses -> analyse d'une requête (règles + LLM + HypoPG)
-> décision humaine Approuver / Rejeter -> journal d'audit.
L'interface ne parle qu'à l'API : elle n'a aucun accès direct à la base.
"""

import os
from typing import Any

import httpx
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000")

st.set_page_config(page_title="SQL Agent", page_icon="🔍", layout="wide")
st.title("🔍 SQL Agent")
st.caption("Repère, explique et corrige les requêtes SQL lentes – sans modifier la base.")

# --- État de l'API ---
try:
    health = httpx.get(f"{API_URL}/health", timeout=5).json()
except httpx.HTTPError:
    st.error(f"API injoignable sur {API_URL}. Vérifiez que le service « api » est démarré.")
    st.stop()

st.sidebar.success(f"API connectée – v{health['version']}")

# --- État des composants (scénarios dégradés) ---
try:
    status = httpx.get(f"{API_URL}/status", timeout=15).json()
except httpx.HTTPError:
    status = None

if status:
    st.sidebar.markdown("**État des composants**")
    for label, key in (("Base de données", "database"), ("LLM (Ollama)", "llm")):
        comp = status[key]
        (st.sidebar.success if comp["ok"] else st.sidebar.warning)(f"{label} : {comp['detail']}")
    if status["mode"] == "indisponible":
        st.error(
            "La base de données est injoignable : aucune analyse n'est possible pour le moment. "
            "Vérifiez que le service « db » est démarré (`docker compose up -d db`)."
        )
        st.stop()
    if status["mode"] == "dégradé":
        st.info(
            "Mode dégradé : le LLM est indisponible. Le diagnostic par règles et la validation "
            "des index avec HypoPG fonctionnent ; seule l'explication en langage naturel manque."
        )

# --- F1 : requêtes les plus coûteuses ---
st.header("1. Requêtes les plus coûteuses")

col1, col2, col3 = st.columns([2, 2, 1])
order_label = col1.radio(
    "Classer par",
    ["Temps total (charge serveur)", "Temps moyen (par appel)"],
    horizontal=True,
)
order_by = "total" if order_label.startswith("Temps total") else "mean"
limit = col2.slider("Nombre de requêtes", min_value=5, max_value=50, value=10, step=5)
col3.write("")
col3.button("🔄 Actualiser", use_container_width=True)

try:
    resp = httpx.get(
        f"{API_URL}/slow-queries", params={"limit": limit, "order_by": order_by}, timeout=15
    )
except httpx.HTTPError:
    st.error("L'API ne répond pas.")
    st.stop()

if resp.status_code != 200:
    st.error(resp.json().get("detail", f"Erreur {resp.status_code}"))
    st.stop()

queries: list[dict[str, Any]] = resp.json()
if queries:
    st.dataframe(
        [
            {
                "Rang": i,
                "Requête": q["query"],
                "Temps moyen (ms)": q["mean_ms"],
                "Appels": q["calls"],
                "Temps total (ms)": q["total_ms"],
                "Part du total (%)": q["share_pct"],
            }
            for i, q in enumerate(queries, start=1)
        ],
        hide_index=True,
        use_container_width=True,
        column_config={
            "Part du total (%)": st.column_config.ProgressColumn(
                "Part du total (%)", min_value=0, max_value=100, format="%.1f %%"
            ),
            "Requête": st.column_config.TextColumn("Requête", width="large"),
        },
    )
    st.caption(
        "Les valeurs des requêtes sont remplacées par $1, $2… : pg_stat_statements regroupe "
        "les requêtes de même forme."
    )
else:
    st.info(
        "Rien à optimiser pour l'instant : aucune requête enregistrée. "
        "Générez du trafic avec `docker compose run --rm workload`, ou collez une requête "
        "ci-dessous."
    )

# --- F2 à F5 : analyse d'une requête ---
st.header("2. Analyser une requête")

PASTE = "(coller ma propre requête)"
choices = [PASTE] + [f"{i}. {q['query'][:110]}" for i, q in enumerate(queries, start=1)]
choice = st.selectbox("Requête à analyser", choices, index=1 if queries else 0)
default_sql = "" if choice == PASTE else queries[choices.index(choice) - 1]["query"]
sql = st.text_area("SQL (lecture seule)", value=default_sql, height=110)

if st.button("🔍 Analyser avec l'agent", type="primary", disabled=not sql.strip()):
    with st.spinner("Analyse en cours : règles, puis LLM (20 à 60 s sur processeur), puis HypoPG…"):
        try:
            r = httpx.post(f"{API_URL}/explain", json={"sql": sql}, timeout=300)
        except httpx.HTTPError as exc:
            st.error(f"L'API ne répond pas : {exc}")
            st.stop()
    if r.status_code != 200:
        st.error(r.json().get("detail", f"Erreur {r.status_code}"))
        st.session_state.pop("analysis", None)
    else:
        st.session_state["analysis"] = {"sql": sql, "result": r.json()}
        st.session_state["decisions"] = {}

analysis = st.session_state.get("analysis")
if analysis:
    res = analysis["result"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Cause", res["primary_cause"] or "aucune")
    c2.metric("Explication par", "LLM" if res["source"] == "llm" else "règles")
    if res["llm_seconds"] is not None:
        c3.metric("Temps du LLM", f"{res['llm_seconds']} s")

    st.subheader("Explication")
    if res["source"] == "llm":
        st.caption(f"Rédigée par {res['llm_model']}. Le LLM propose, la mesure HypoPG décide.")
    elif res["llm_message"]:
        st.warning(res["llm_message"])
    st.markdown(f"> {res['explanation']}")

    if res["rewrite"]:
        st.markdown("**Réécriture proposée** (affichée seulement, jamais exécutée) :")
        st.code(res["rewrite"], language="sql")

    for rej in res["rejected_indexes"]:
        st.warning(f"Index proposé par le LLM refusé : `{rej['ddl']}` – {rej['reason']}")

    st.subheader("Index testés avec HypoPG (index hypothétiques, rien n'est créé)")
    val = res["validation"]
    if val["evaluations"]:
        kept = set(val["accepted"])
        st.dataframe(
            [
                {
                    "Index": e["ddl"],
                    "Gain estimé (%)": e["gain_pct"],
                    "Utilisé par PostgreSQL": "oui" if e["used"] else "non",
                    "Taille (Mo)": e["size_mb"],
                    "Retenu (gain ≥ 30 %)": "✅" if e["ddl"] in kept else "❌",
                }
                for e in val["evaluations"]
            ],
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.caption("Aucun index à tester.")
    st.info(res["recommendation"])

    # --- F7 : décision humaine ---
    st.subheader("3. Décision")
    if not val["accepted"]:
        st.caption("Aucun index retenu : rien à approuver.")
    decisions: dict[str, str] = st.session_state.setdefault("decisions", {})
    for n, ddl in enumerate(val["accepted"]):
        st.code(ddl, language="sql")
        if ddl in decisions:
            st.success(decisions[ddl])
            continue
        comment = st.text_input("Commentaire (facultatif)", key=f"comment-{n}")
        b1, b2, _ = st.columns([1, 1, 4])
        choice_made = None
        if b1.button("✅ Approuver", key=f"ok-{n}"):
            choice_made = "approuvée"
        if b2.button("❌ Rejeter", key=f"ko-{n}"):
            choice_made = "rejetée"
        if choice_made:
            d = httpx.post(
                f"{API_URL}/decision",
                json={
                    "sql": analysis["sql"],
                    "index": ddl,
                    "decision": choice_made,
                    "comment": comment,
                },
                timeout=15,
            )
            if d.status_code == 200:
                decisions[ddl] = d.json()["message"]
                st.rerun()
            else:
                st.error(d.json().get("detail", f"Erreur {d.status_code}"))

# --- F6 : journal d'audit ---
st.header("4. Journal d'audit")
with st.expander("Voir les 20 dernières actions de l'agent", expanded=False):
    try:
        events = httpx.get(f"{API_URL}/audit", params={"limit": 20}, timeout=15).json()
    except httpx.HTTPError:
        events = []
    if events:
        st.dataframe(
            [
                {
                    "Date (UTC)": e["date"],
                    "Action": e["action"],
                    "Décision": e["decision"],
                    "Requête / index": e["sql"],
                    "Détail": e["detail"],
                }
                for e in events
            ],
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.caption("Journal vide pour l'instant.")
