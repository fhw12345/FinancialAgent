"""Sub-Agents Module: Specialist agents powered by native LangGraph ReAct graphs.

Sub-agents are the second layer in the hierarchical agent architecture:
    Main Agent -> Sub-Agents -> Preloaded Domain Skills (SKILL.md) -> Domain Tools

Each sub-agent:
- Has a specific domain expertise (Technical, News, Financial, Debater)
- Receives preloaded domain SKILL.md workflows directly in its system prompt
- Is hard-bound ONLY to its domain-specific financial/market/SEC/search tools
  via ``langgraph.prebuilt.create_react_agent`` (no extraneous virtual
  filesystem, shell, or planning tool schemas to pollute LLM tool selection).
"""

import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog
from langgraph.prebuilt import create_react_agent

if TYPE_CHECKING:
    from langgraph.graph.state import CompiledStateGraph

logger = structlog.get_logger()

# Root directory for all skills (parent of technical/, financial/, etc.)
_SKILLS_ROOT = Path(__file__).resolve().parent.parent / "skills"
# Kept for backward compatibility with callers/tests referencing _BACKEND_ROOT
_BACKEND_ROOT = str(_SKILLS_ROOT.parent)


def _load_domain_skills_prompt(skills_path: Path) -> str:
    """Inline domain SKILL.md files into system prompt for zero-overhead execution."""
    if not skills_path.is_dir():
        return ""
    blocks: list[str] = []
    for skill_file in sorted(skills_path.rglob("SKILL.md")):
        try:
            text = skill_file.read_text(encoding="utf-8").strip()
            if text:
                blocks.append(f"### Skill: {skill_file.parent.name}\n{text}")
        except OSError:
            continue
    if not blocks:
        return ""
    return "\n\n## Preloaded Domain Skills\n\n" + "\n\n".join(blocks)


@dataclass
class SubAgentConfig:
    """Configuration for a sub-agent."""

    name: str
    description: str
    system_prompt: str
    metadata: dict[str, Any] = field(default_factory=dict)


class DeepSubAgent:
    """Specialist sub-agent wrapping a compiled native LangGraph ReAct graph."""

    def __init__(
        self,
        config: SubAgentConfig,
        graph: "CompiledStateGraph[typing.Any, typing.Any, typing.Any, typing.Any]",
        tool_names: list[str],
    ):
        self.config = config
        self.graph = graph
        self.tool_names = tool_names

        logger.info(
            "DeepSubAgent initialized",
            name=config.name,
            custom_tools=len(tool_names),
        )

    def get_tool_names(self) -> list[str]:
        """Get names of domain tools bound to this sub-agent for event emission."""
        return self.tool_names


def create_deep_subagent(
    config: SubAgentConfig,
    model: Any,
    tools: list[Callable[..., typing.Any]],
    skills_dir: str,
) -> DeepSubAgent:
    """Create a specialist DeepSubAgent using native LangGraph ``create_react_agent``.

    Inlines all ``SKILL.md`` workflows under ``skills_dir`` directly into the
    sub-agent system prompt and binds strictly the domain tools — eliminating
    unused filesystem/todo tool schemas and prompt/tool-surface contradictions.

    Args:
        config: SubAgentConfig with name, description, system prompt
        model: LangChain chat model routed through the unified LLM control plane
        tools: List of domain-specific tool functions
        skills_dir: Path to the skills directory for this domain

    Returns:
        DeepSubAgent wrapping a compiled LangGraph state graph
    """
    from ...services.evidence.context import install_tools

    install_tools(tools)
    tool_names = [getattr(t, "name", str(t)) for t in tools]

    skills_path = Path(skills_dir)
    skill_guidance = _load_domain_skills_prompt(skills_path)
    efficiency_guard = (
        "\n\nRUNTIME EXECUTION DISCIPLINE (STRICT):\n"
        "- Your domain skill workflows are already preloaded below.\n"
        "- Only invoke your bound financial/market/SEC/search data tools, "
        "batching them in 1-2 parallel turns (at most 6-8 tool calls total).\n"
    )
    full_system_prompt = config.system_prompt + efficiency_guard + skill_guidance

    graph = create_react_agent(
        model=model,
        tools=tools,
        prompt=full_system_prompt,
        name=config.name,
    )

    return DeepSubAgent(config=config, graph=graph, tool_names=tool_names)


# Re-export for convenience
__all__ = [
    "DeepSubAgent",
    "SubAgentConfig",
    "create_deep_subagent",
]
