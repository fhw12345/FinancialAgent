---
title: Unified Multi-Vendor LLM Provider & Role Routing Framework
status: shipped
version: backend@0.62.0, frontend@0.43.0
last_updated: 2026-12-17
owner: maintainer
related_paths:
  - backend/src/services/llm/
  - backend/src/agent/routed_chat_model.py
  - backend/src/agent/llm_factory.py
  - backend/src/agent/copilot_chat_model.py
  - backend/src/api/llm.py
  - backend/src/core/config.py
  - frontend/src/pages/ModelsPage.tsx
  - frontend/src/components/llm/
  - frontend/src/services/llm.ts
  - frontend/e2e/unified-llm.spec.ts
---

# Unified Multi-Vendor LLM Provider & Role Routing Framework

## Scope

Rebuild the LLM connection and routing layer so users can connect multiple official and custom LLM providers directly from the frontend **Models** tab (`LLM_PROVIDER=unified`), discover real available models per provider, and assign each of the 15 agent roles to any connected provider, model, and reasoning effort level with zero backend restart required.

Supported providers in the unified control plane:

- **Anthropic (Claude)** — Official API Key (`https://api.anthropic.com`, locked official host, `/v1/models` discovery, `ChatAnthropic` with `effort` support).
- **Google Gemini** — Official Gemini API Key (`https://generativelanguage.googleapis.com`, locked official host, `/v1beta/models` discovery, `ChatGoogleGenerativeAI` with `thinking_level` support).
- **GitHub Copilot (GHC)** — Native GitHub Device OAuth reusing `services/copilot/` (`openai-responses` + `openai-completions`, catalog-declared `reasoning_effort`).
- **OpenAI** — Official API Key (`https://api.openai.com/v1`, locked official host, `/v1/models` discovery, native `httpx` streaming `OpenAICompatibleChatModel` with `reasoning_effort`).
- **Custom OpenAI-Compatible & Custom Anthropic-Compatible** — User-supplied `http(s)` Base URL (e.g., local Ollama / vLLM / self-hosted gateways), optional API key, and manual model ID fallback when `/models` is unavailable.

Existing environment-driven modes (`maestro`, `anthropic`, `copilot_reverse`, `github_copilot`) remain intact for backward compatibility and CI E2E fixtures.

## Architecture & Contracts

- **Lazy Role Proxy (`RoutedChatModel`)**: `get_llm(role)` returns a lazy `BaseChatModel` proxy under `LLM_PROVIDER=unified`. Singleton agents (`FinancialAnalysisReActAgent`, `DeepReActAgent`, `StreamingLLMClient`) no longer freeze startup provider credentials; routing edits apply immediately to all new runs.
- **Request Snapshot & Tool-Loop Freezing**: `LLMContextMiddleware` captures an immutable `LLMRoutingSnapshot` per HTTP request (inherited by background asyncio tasks). Within a single role's tool loop, `RoutedChatModel` stays bound to the initial `(provider, model, generation, reasoning_effort)`. Disconnecting a provider bumps its `generation` and rejects stale tool loops with `409 session_changed`.
- **Per-Model Reasoning Effort**: Both `default_target` and each role override carry an optional `reasoning_effort`, validated against the model descriptor's supported effort list before saving (`422 unsupported_reasoning_effort` on invalid combinations) and translated to each vendor's native parameter (`effort`, `thinking_level`, `reasoning.effort`, or `reasoning_effort`).
- **Local Private Storage & Security**: Credentials and routing state are persisted in `~/.financial-agent/llm/state.sqlite3` (`0700` dir / `0600` file, single-row CAS). Existing Copilot credentials/roles auto-migrate on first read. Secrets are never returned in API responses, logs, `AgentRun`, or browser storage (only non-reversible masked hints). Control endpoints require `X-Financial-Agent-Local: 1`, trusted `Origin`, `Cache-Control: no-store`, and rate limiting.
- **Optimistic Concurrency & Explicit Probing**: `PUT /api/llm/routing` enforces whole-map validation and `expected_revision` CAS (`409 routing_changed_reload` on stale writes). `POST /api/llm/test` performs one explicit bounded structured-output probe (max 512 output tokens) only when triggered by the user.

## API Surface

- `GET /api/llm/status` — Public status of all providers, discovered models, global default target, role overrides, `routing_revision`, and mode (`ui` vs `env`).
- `POST /api/llm/providers/{provider}/configure` — Save official API key or custom endpoint config and refresh catalog.
- `POST /api/llm/providers/{provider}/models/refresh` — Refresh available models from upstream.
- `POST /api/llm/providers/{provider}/disconnect` — Clear local credentials and invalidate old provider generation.
- `PUT /api/llm/routing` — Atomically update `default_target` and `role_overrides` with optimistic revision check.
- `POST /api/llm/test` — Explicit bounded structured-output connection check for a specific `(provider, model)` or `role`.

## Validation & Evidence

- **Backend**: `black`, `ruff`, strict `mypy` (365 source files, 0 issues), `bandit -ll -ii` (0 issues), and `pytest` (`test_unified_llm.py`, `test_llm_factory.py`, `test_copilot_factory.py`, `test_copilot_role_routing.py`, `test_copilot_security.py` — all passing).
- **Frontend**: `tsc --noEmit`, `eslint --max-warnings 0` on all new/modified production files, `vitest --run` (34 files, 283 passed including `ModelsPage.test.tsx`), and `vite build`.
- **Recorded Real-Stack Playwright E2E** (`docker-compose.unified-llm.yml`, `frontend/e2e/unified-llm.spec.ts`): verified invalid key rejection, connecting all 4 official providers + custom endpoint, secret redaction, cross-vendor role routing & per-role probes, reload persistence, hot-switching live Chat from OpenAI to Anthropic without restart, stale revision `409` rejection, and disconnected-provider UI guardrails.
  - [Multi-vendor connections and role routing](assets/unified-llm/01-unified-models-connected.png)
  - [Disconnected provider & optimistic guardrails](assets/unified-llm/02-disconnected-and-guardrails.png)
- **Live Real-Account Verification** (`docker-compose.unified-llm-live.yml`): verified native GitHub Copilot OAuth login, 16-model live catalog discovery with per-model `reasoning_efforts`, structured probe on `gpt-5.6-sol-fast (effort=high)`, and multi-vendor three-way adversarial debate routing (OpenAI `gpt-6.3-astra` defender vs xAI `grok-4.7` debater vs Google `gemini-4-neon` verdict).
