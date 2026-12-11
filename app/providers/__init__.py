from app.config import Settings
from app.providers.base import CostProvider, DailyCost


def get_provider(settings: Settings) -> CostProvider:
    if settings.cost_provider == "anthropic":
        if not settings.anthropic_admin_key:
            raise RuntimeError("COST_PROVIDER=anthropic needs ANTHROPIC_ADMIN_KEY")
        from app.providers.anthropic_provider import AnthropicCostProvider

        return AnthropicCostProvider(settings.anthropic_admin_key)
    if settings.cost_provider == "mock":
        from app.providers.mock_provider import MockCostProvider

        return MockCostProvider()
    raise RuntimeError(f"Unknown COST_PROVIDER: {settings.cost_provider!r}")


__all__ = ["CostProvider", "DailyCost", "get_provider"]
