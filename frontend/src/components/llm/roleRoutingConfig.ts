import { reasoningEffortSchema, type ReasoningEffort } from "../../services/llm";

export type RoleDraftItem = {
  encoded: string;
  effort: ReasoningEffort | "";
};

export const ROLE_GROUPS: Array<{
  id: string;
  zh: string;
  en: string;
  roles: string[];
}> = [
  {
    id: "core",
    zh: "核心对话与工具执行",
    en: "Core Chat & Tool Execution",
    roles: ["simple_chat", "react_agent", "router"],
  },
  {
    id: "portfolio",
    zh: "投资组合研究与决策",
    en: "Portfolio Research & Decisions",
    roles: ["portfolio_research", "portfolio_decisions", "consistency_check"],
  },
  {
    id: "deep",
    zh: "Deep Research 多专家协作",
    en: "Deep Research Multi-Agent",
    roles: [
      "deep_planner",
      "sub_technical",
      "sub_news",
      "sub_financial",
      "sub_debater",
      "verdict",
    ],
  },
  {
    id: "aux",
    zh: "辅助系统任务",
    en: "Auxiliary Tasks",
    roles: ["summary", "translation", "eval_judge"],
  },
];

export function parseEffort(raw: string): ReasoningEffort | "" {
  if (!raw) return "";
  const parsed = reasoningEffortSchema.safeParse(raw);
  return parsed.success ? parsed.data : "";
}
