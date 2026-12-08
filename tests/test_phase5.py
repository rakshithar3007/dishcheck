"""Phase 5 Groq client (openai/gpt-oss-20b) and RAG pipeline tests."""

import pytest

from src.rag.llm_client import GroqLLMClient, LLMConfigurationError
from src.rag.pipeline import DishCheckPipeline, SYSTEM_PROMPT


class StubLLMClient:
    """Deterministic stub LLM for testing Phase 5 pipeline without API calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        return (
            "- **Quick Verdict:** Reviewers praise the aroma and layered seasoning, "
            "though heat tolerance divides opinions.\n"
            "- **Best For:** Diners who enjoy medium-to-high spice and fragrant biryani "
            "([REV00101], [REV00102]).\n"
            "- **Heads-Up:** Low-tolerance diners found the chilli too strong ([REV00104]).\n"
            "Note: Synthetic test reviews only, not genuine customer feedback."
        )


def test_groq_client_defaults_to_gpt_oss_20b() -> None:
    """Verify free-tier Groq model defaults to openai/gpt-oss-20b, temp=0.2, max_tokens=500."""
    client = GroqLLMClient(api_key="test-key")
    assert client.model == "openai/gpt-oss-20b"
    assert client.temperature == 0.2
    assert client.max_tokens == 500


def test_ec031_missing_groq_api_key_raises_configuration_error() -> None:
    """EC-031: Missing or placeholder GROQ_API_KEY fails cleanly."""
    client = GroqLLMClient(api_key="")
    with pytest.raises(LLMConfigurationError):
        client.generate("sys", "user")


def test_system_prompt_rules() -> None:
    """Verify SYSTEM_PROMPT enforces evidence-only, fallback, and consensus format."""
    assert "EVIDENCE ONLY" in SYSTEM_PROMPT
    assert "Not enough information available." in SYSTEM_PROMPT
    assert "Quick Verdict" in SYSTEM_PROMPT
    assert "Best For" in SYSTEM_PROMPT
    assert "Heads-Up" in SYSTEM_PROMPT
    assert "SYNTHETIC DISCLOSURE" in SYSTEM_PROMPT


def test_scenario1_biryani_spice_consensus() -> None:
    """Scenario 1: Conflicting spice feedback on DISH001 produces preference-framed answer."""
    stub = StubLLMClient()
    pipeline = DishCheckPipeline(llm_client=stub)

    resp = pipeline.ask(
        "Is Hyderabadi Chicken Dum Biryani too spicy?",
        restaurant_id="REST001",
        dish_id="DISH001",
    )

    assert resp.status == "answered"
    assert resp.dish_id == "DISH001"
    assert len(stub.calls) == 1
    assert "<DISH_PROFILE>" in stub.calls[0][1]
    assert "<RETRIEVED_REVIEWS>" in stub.calls[0][1]
    assert "Quick Verdict" in resp.answer
    assert "REV00101" in resp.citations
    assert "REV00104" in resp.citations
    assert resp.is_synthetic is True


def test_scenario2_unknown_restaurant_short_circuits() -> None:
    """Scenario 2: Nothing matches (unknown restaurant) short-circuits without calling Groq."""
    stub = StubLLMClient()
    pipeline = DishCheckPipeline(llm_client=stub)

    resp = pipeline.ask("How is the biryani?", restaurant_id="REST999")
    assert resp.status == "insufficient_evidence"
    assert resp.answer == "Not enough information available."
    assert len(stub.calls) == 0
    assert resp.is_synthetic is True
