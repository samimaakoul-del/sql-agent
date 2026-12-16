"""Configuration lue depuis les variables d'environnement (ou le fichier .env)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Connexion PostgreSQL en LECTURE SEULE (garde-fou F6)
    database_url: str = "postgresql://agent_ro:agent_ro@localhost:5433/shop"

    # Ollama (LLM local)
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:3b"
    # Moteur de l'agent : « ollama », « maison » (mini-LLM entraîné par l'équipe) ou
    # « maison-non-entraine » (le même avant entraînement, témoin) – voir docs/MINI_LLM.md
    llm_backend: str = "ollama"
    # Délai maximal d'une réponse du LLM (sur processeur : ~20 s, ~60 s au premier appel)
    llm_timeout: float = 120.0

    # Journal d'audit (F6) : une ligne JSON par action de l'agent
    audit_log: str = "logs/audit.jsonl"

    # Nombre de requêtes lentes renvoyées par défaut (F1)
    top_n: int = 10


settings = Settings()
