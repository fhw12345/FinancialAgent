"""
Sub-Agents Module: Specialist agents powered by deepagents library.

Sub-agents are the second layer in the hierarchical agent architecture:
    Main Agent -> Sub-Agents -> Skills (SKILL.md) -> Tools

Each sub-agent:
- Has a specific domain expertise (Technical, News, Financial, Debater)
- Uses SKILL.md files for progressive disclosure via deepagents SkillsMiddleware
- Has access to built-in filesystem tools for reading skill files
- Strategically uses domain-specific tools as directed by skills

Architecture:
    Sub-Agent receives task from Main Agent
    -> deepagents reads SKILL.md frontmatter (name + description)
    -> LLM reads full SKILL.md on demand via read_file
    -> Follows skill workflow instructions
    -> Uses tools as directed by skill
    -> Returns analysis to Main Agent
"""

import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
from deepagents.middleware.filesystem import FilesystemPermission

if TYPE_CHECKING:
    from langgraph.graph.state import CompiledStateGraph

logger = structlog.get_logger()

# Root directory for all skills (parent of technical/, financial/, etc.)
_SKILLS_ROOT = Path(__file__).resolve().parent.parent / "skills"
# Backend root for FilesystemBackend (the agent/ directory)
_BACKEND_ROOT = str(_SKILLS_ROOT.parent)


@dataclass
class SubAgentConfig:
    """Configuration for a sub-agent."""

    name: str
    description: str
    system_prompt: str
    metadata: dict[str, Any] = field(default_factory=dict)


class DeepSubAgent:
    """
    Sub-agent powered by deepagents library.

    Wraps a create_deep_agent() compiled graph with metadata
    needed by the orchestrator (name, tool names for events).
    """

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
        """Get names of custom (non-built-in) tools for event emission."""
        return self.tool_names


def create_deep_subagent(
    config: SubAgentConfig,
    model: Any,
    tools: list[Callable[..., typing.Any]],
    skills_dir: str,
) -> DeepSubAgent:
    """
    Create a DeepSubAgent using deepagents library.

    Args:
        config: SubAgentConfig with name, description, system prompt
        model: LangChain chat model routed through Agent Maestro
        tools: List of domain-specific tool functions
        skills_dir: Path to the skills directory for this domain

    Returns:
        DeepSubAgent wrapping a compiled deep agent graph
    """
    from ...services.evidence.context import install_tools

    install_tools(tools)
    tool_names = [getattr(t, "name", str(t)) for t in tools]

    # FilesystemBackend(virtual_mode=True) resolves paths relative to _BACKEND_ROOT
    # (the agent/ directory), so convert host paths under _BACKEND_ROOT into
    # POSIX virtual paths like "/skills/technical".
    skills_path = Path(skills_dir)
    backend_root = Path(_BACKEND_ROOT).resolve()
    try:
        rel_skills = skills_path.resolve().relative_to(backend_root).as_posix()
        virtual_skills_dir = f"/{rel_skills.lstrip('/')}"
    except ValueError:
        virtual_skills_dir = (
            skills_dir if skills_dir.startswith("/") else f"/{skills_dir}"
        )

    # Restrict filesystem access to read-only within /skills/** so subagents
    # can load SKILL.md files without running slow/unrelated grep/ls/write calls
    # across the repository source tree.
    permissions = [
        FilesystemPermission(operations=["read"], paths=["/skills/**"], mode="allow"),
        FilesystemPermission(operations=["read", "write"], paths=["/**"], mode="deny"),
    ]

    graph = create_deep_agent(
        model=model,
        tools=tools,
        skills=[virtual_skills_dir],
        permissions=permissions,
        backend=FilesystemBackend(root_dir=_BACKEND_ROOT, virtual_mode=True),
        system_prompt=config.system_prompt,
    )

    return DeepSubAgent(config=config, graph=graph, tool_names=tool_names)


# Re-export for convenience
__all__ = [
    "DeepSubAgent",
    "SubAgentConfig",
    "create_deep_subagent",
]
