"""Resolve request overrides without leaking a saved key across providers."""
from opencut.core.llm import LLMConfig, OPENROUTER_DEFAULT_MODEL, validate_openrouter_model

PROVIDERS = {"ollama", "openai", "anthropic", "gemini", "openrouter"}


def resolve_llm_config(overrides=None):
    from opencut.user_data import load_llm_settings
    saved = load_llm_settings()
    values = overrides or {}
    if not isinstance(values, dict):
        raise ValueError("LLM configuration must be an object")
    for field in ("provider", "model", "api_key", "base_url"):
        if values.get(field) is not None and not isinstance(values[field], str):
            raise ValueError(f"'{field}' must be a string")
    provider = (values.get("provider") or saved.get("provider") or "ollama").strip().lower()
    if provider not in PROVIDERS:
        raise ValueError("Invalid LLM provider")
    same_provider = provider == saved.get("provider")
    def value(field):
        supplied = (values.get(field) or "").strip()
        if field == "api_key" and supplied.startswith("***"):
            supplied = ""
        return supplied or (saved.get(field, "") if same_provider else "")
    model = value("model")
    if provider == "openrouter":
        model = validate_openrouter_model(model or OPENROUTER_DEFAULT_MODEL)
    if not model and provider != "ollama":
        raise ValueError("Enter a model name for the selected provider")
    return LLMConfig(provider=provider, model=model or LLMConfig().model, api_key=value("api_key"),
                     base_url=value("base_url") or (LLMConfig().base_url if provider == "ollama" else ""), max_tokens=saved.get("max_tokens", 2000),
                     temperature=saved.get("temperature", 0.3))
