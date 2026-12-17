"""Tests for debater sub-agent with independent tools."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from src.agent.subagents.debater import (
    TERMINATION_SIGNAL,
    create_debater_subagent,
)


class TestDebaterSubagent:
    """Test debater uses only independent tools."""

    @patch("src.agent.subagents.debater.create_deep_subagent")
    def test_debater_has_independent_tools_only(self, mock_create: MagicMock) -> None:
        """Debater must NOT use Alpha Vantage tools."""
        # Return a mock DeepSubAgent that exposes tool_names from the call
        mock_subagent = MagicMock()
        mock_create.return_value = mock_subagent

        mock_model = MagicMock()
        mock_context = MagicMock()
        mock_context.to_context_header.return_value = "test context"

        create_debater_subagent(
            model=mock_model,
            context=mock_context,
            exa_api_key="test-key",
        )

        # Verify tools passed to create_deep_subagent
        call_kwargs = mock_create.call_args
        tools = call_kwargs.kwargs.get("tools") or call_kwargs[1].get("tools")
        tool_names = [getattr(t, "name", str(t)) for t in tools]

        assert "fetch_yfinance_news" in tool_names
        assert "search_web_exa" in tool_names
        # Must NOT have Alpha Vantage tools
        assert "get_company_overview" not in tool_names
        assert "get_news_sentiment" not in tool_names
        assert "get_financial_statements" not in tool_names

    def test_termination_signal_unchanged(self) -> None:
        assert TERMINATION_SIGNAL == "NO FURTHER CONCERNS"

    def test_all_debater_skills_require_unfenced_pure_json(self) -> None:
        skills_root = Path(__file__).parents[1] / "src" / "agent" / "skills" / "debater"
        for skill_name in (
            "fact-checking",
            "counter-evidence",
            "risk-assessment",
            "assumption-testing",
        ):
            content = (skills_root / skill_name / "SKILL.md").read_text(
                encoding="utf-8"
            )
            assert "Return one JSON object only, without Markdown fences:" in content
            assert "```" not in content

    def test_create_deep_subagent_uses_virtual_skills_path_and_readonly_permissions(
        self,
    ) -> None:
        """Virtual FilesystemBackend must receive virtual /skills/... path and deny repo-wide grep."""
        from deepagents.backends import FilesystemBackend
        from deepagents.middleware.skills import _list_skills
        from src.agent.subagents import (
            _BACKEND_ROOT,
            _SKILLS_ROOT,
            SubAgentConfig,
            create_deep_subagent,
        )

        with patch("src.agent.subagents.create_deep_agent") as mock_deep:
            mock_deep.return_value = MagicMock()
            create_deep_subagent(
                config=SubAgentConfig(
                    name="technical_analyst",
                    description="tech",
                    system_prompt="prompt",
                ),
                model=MagicMock(),
                tools=[],
                skills_dir=str(_SKILLS_ROOT / "technical"),
            )

        kwargs = mock_deep.call_args.kwargs
        assert kwargs["skills"] == ["/skills/technical"]
        assert len(kwargs["permissions"]) == 2
        assert kwargs["permissions"][0].paths == ["/skills/**"]
        assert kwargs["permissions"][0].mode == "allow"
        assert kwargs["permissions"][1].paths == ["/**"]
        assert kwargs["permissions"][1].mode == "deny"

        # Verify actual deepagents skill loader discovers all domain SKILL.md files
        backend = FilesystemBackend(root_dir=_BACKEND_ROOT, virtual_mode=True)
        for domain, expected_min in (
            ("technical", 3),
            ("news", 3),
            ("financial", 3),
            ("debater", 4),
        ):
            skills = _list_skills(backend, f"/skills/{domain}")
            assert len(skills) >= expected_min

