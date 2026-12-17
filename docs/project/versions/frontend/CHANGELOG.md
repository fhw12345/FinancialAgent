# Frontend Changelog

All notable changes to the Financial Agent Frontend will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.43.0] - 2026-12-17

### Models settings center with multi-vendor connections, role routing & effort

- Adds dedicated top-level **Models** tab (`ModelsPage.tsx`, `ProviderCard.tsx`, `RoleRoutingTable.tsx`, `services/llm.ts`) for connecting official Claude, Gemini, OpenAI, GitHub Copilot, and custom OpenAI/Anthropic endpoints directly in the browser.
- Supports global default `(provider, model, reasoning_effort)` plus independent cross-vendor model and reasoning-effort overrides across all 15 agent roles, with optimistic revision locking, per-role explicit connection probes, and disconnected-provider warnings.
- Adds unit tests (`ModelsPage.test.tsx`) and real-browser Playwright E2E coverage (`e2e/unified-llm.spec.ts`) with curated screenshots under `docs/features/assets/unified-llm/`.

## [0.42.0] - 2026-10-12

### Post-cost target review contract and sizing receipts

- Adds explicit confirmation of the after-cost target basis without filling personal numeric defaults or migrating older policy versions.
- Displays allocator/basis, cost-aware equity and original versus achieved target weights separately; quantity precision does not rewrite targets or override policy limits.
- Reads legacy/new allocator and model-prompt versions safely; deterministic recorded-provider browser regression covers the captured 30% geometry, approval without ledger changes, and an above-cap target still blocked.
- Shipped via protected PR#24 (`e6d680f`) after281 frontend tests,62 deterministic final-image executions and hosted38233353603. PAPER browser waits now track committed UI sequence/form remount without weakening financial assertions, retries or timeouts.

## [0.41.1] - 2026-10-09

### Synthetic-portfolio model-decision browser acceptance

- Adds real UI/API decision/replay/conditional approval scenarios for six portfolio shapes and three zero-call prerequisites, retaining all case results before aggregate checks.
- Curated test screenshots label synthetic inputs and live versus recorded models. Production UI and personal defaults are unchanged.
- Shipped via protected PR #22 (`7e6f490`) after 280 tests, 60 deterministic image-browser executions plus the distinct 9-case live batch, and CI37916743724. The live report retains the blocked boundary case and does not claim live approval-positive coverage or profitability.

## [0.41.0] - 2026-10-08

### Offline-friendly manual PAPER scenarios

- Adds a separate opt-in PAPER panel with blank capital/cost/universe inputs, explicit manual journal consent and no real-holdings copy or model call.
- Displays exact cash/FIFO basis/fees, manual scenario P&L, per-trade receipts, immutable events and read-only manifest export.
- Requires corporate-action reconciliation before explicitly refreshing closing marks; missing marks remain unavailable and old session/ledger values remain visibly stale.
- No scheduler, automatic next-open/backdated fill, stop-loss monitoring or real/AI-approved trade. Shipped through protected PR #20 (`70c90ff`) after 280 frontend tests, 51 final-image cases, two clean builds and CI 37759803259; live read-only UI requires explicit blank inputs/consent and makes no model/trade calls.

## [0.40.0] - 2026-09-22

### Model investment decisions

- Adds an explicit review-policy choice for model decisions, with required open/exit answers and acknowledgment; nothing is preselected.
- Adds a paid, consent-gated "Get model decision" action, the model's explicit actions/targets/rationale/risks/triggers/provenance, blocked reasons, and re-validation without a new model call.
- Labels review batches that originate from a model recommendation; human approval, subset checks and no-trade semantics are unchanged.
- Shipped through protected PR #18 (`afac9c2`) after 278 tests, 46 final-image cases and CI 35854518856.

## [0.39.0] - 2026-09-18

### Manual target proposals and paper-review approval

- Adds blank-until-confirmed review-policy inputs, instrument/evidence limitations, explicit target weights and code-calculated reference quantities.
- Displays deterministic readiness, gate reasons, sealed/policy IDs, subset approval receipts and stale/cancelled/superseded history separately from non-actionable research.
- Requires human subset confirmation; approval never submits a trade or changes holdings/cash, and independent manual bookkeeping invalidates old eligibility.
- Preserves research/legacy safety notices, runtime response validation and explicit failure states; no model inference on opening or saving review settings.
- Adds component tests and real-API ready/approval/missing-data/subset/race/storage-failure scenarios. Shipped through protected PR #16 (`2b8abdd`) after 275 frontend tests, 43 post-review final-image cases, clean builds C/D and CI 35345193633. Live read-only UI verification made no model calls or personal-policy activation.

## [0.38.0] - 2026-09-18

### Research mandate configuration and receipts

- Adds explicit strategy/cost/assumption confirmation with blank numeric inputs, immutable version history and deactivation for future research.
- Displays horizons, benchmark, dated valuation inputs, conditional estimates, monitoring thresholds, stance and stale-version warnings separately from execution prices.
- Reuses the existing HTTP-compatible request ID generator so local non-secure browser contexts cannot crash the form.
- All 272 frontend tests, strict lint/types, 37 final-image scenarios, repeated builds and protected PR #14 CI pass; shipped as `0a9699d`. Live personal strategy remains unconfigured.

## [0.37.0] - 2026-09-17

### Sealed evidence navigation

- Adds canonical dossier/claim/source detail views for Portfolio and restored Deep runs.
- Displays values, units, economic periods, observation/publication/retrieval times, PIT uncertainty and conflicting sources without translating their IDs or numeric fields.
- Explicitly distinguishes field matches from prose/source-truth verification and approval eligibility.
- Adds schema/component and real-API browser coverage; 271 tests, 33 final-image scenarios, two equal-manifest builds and protected PR #12 CI pass; shipped as `86d912e`.

## [0.36.0] - 2026-09-17

### Portfolio risk and non-actionable previews

- Adds explicit daily-close risk refresh, separate account/invested sigma and coverage, confirmed preview-limit form, and current/proposed constraint receipts.
- Shows stale captures and unavailable risk without a zero-risk fallback; risk checks still do not imply ready/approval.
- Supports fractional holding inputs and zero declared cash; labels old sizing controls as model hints, not enforced risk limits.
- Adds runtime schema/component tests and real-API risk browser scenarios. All 269 tests, 30 final-image browser cases, repeated clean builds and protected PR #10 CI pass; shipped as `ef1fd2c`.

## [0.35.0] - 2026-09-16

### Research-only assessments and read-only legacy decisions

- Displays versioned Stage-A safety status/reasons and full research separately from legacy directional metrics.
- Removes AI/legacy Mark Executed, retains old research and P&L, and labels chat/model drafts as unverified research.
- Fixes manual transaction numeric form values so quantity/price changes really auto-calculate total amount.
- Adds response-contract/component/manual-form tests and six real-stack safety scenarios; production lint remains warning-free.
- Shipped through protected PR #8 (`5ce5d8a`) after final-image and hosted validation; no ready/approval UI or automatic trading is enabled.

## [0.34.0] - 2026-09-16

### Copilot role configuration

- Adds default inheritance, explicit multi-vendor preset drafts, per-role model/API display and allowance-labeled role tests.
- Rejects stale settings and late save responses after logout, preserving the user's newer state.
- Adds real-API browser proof of Gemini chat, Grok/Google role tests, persistence and optimistic-concurrency errors.
- Passes 261 tests, zero-warning production lint, unchanged 131-warning test ceiling and protected PR #6 hosted validation.

## [0.33.0] - 2026-09-15

### Native Copilot connection controls

- Adds a bilingual Health panel for device authorization, permitted model selection, explicit allowance-consuming tests, cancellation and local logout.
- Validates API payloads at runtime and ignores late responses after logout/unmount.
- Adds recorded-external/real-API browser proof for login, inference, chat reload, denial, expiration, unavailable models and rate-limit errors.
- Passes 258 tests, zero-warning production lint, unchanged 131-warning test budget, full hosted CI and protected PR #4 publication.

## [0.32.5] - 2026-09-14

### Project hardening closeout and browser acceptance

- Rejects remote Markdown images as well as raw HTML; adds a six-case security corpus.
- Extracts the existing assistant Markdown renderer and repairs an inherited fenced-code text/background contrast defect.
- Verifies real root/Health/OpenAPI versions and refreshes PH-001/005/010 browser evidence.
- Adds isolated deterministic CI smoke for routing, buffered output, replay deduplication and visible configured Prompt versions.
- Adds real Insights shared-prefetch/provider-count/persistence browser evidence and typed provenance/degradation response fields.
- Excludes local env files from the image context; validates two clean images and matching production assets without source/dependency mounts.
- Retains zero-warning production lint and the explicit 131-warning test/E2E follow-up budget.
- Passes hosted PR browser gates and proves browser failures retain traces, screenshots, video and server logs before protected merge.

## [0.32.4] - 2026-08-13

### Added
- Add PH-008 clean-image browser smoke and lock-preserving frontend image validation


## [0.32.3] - 2026-08-06

### Typed frontend boundaries and zero-warning production lint

- Validates unknown SSE envelopes and ignores malformed optional events without corrupting chat state.
- Removes explicit `any` and unsafe propagation from production API, chat, chart, portfolio, and insights boundaries.
- Fixes hook dependencies, typed dictionary access, modal/form accessibility, keyboard resizing, and bounded timestamp-regex coverage.
- Enforces zero ESLint warnings for production source and ratchets the isolated test/E2E warning budget from 435 to 131.
- Adds Playwright recovery evidence for malformed SSE followed by successful streamed completion.

## [0.32.2] - 2026-08-06

### CI smoke isolation

- Separates the Docker-backed loopback Health scenario from deterministic PR browser smoke so CI does not require an unstarted backend process.

## [0.32.1] - 2026-08-06

### Project hardening foundation

- Removes raw HTML parsing from untrusted assistant Markdown and isolates external links.
- Displays authoritative frontend and backend versions on the Health page.
- Adds real-browser hardening coverage for local-stack health, Insights refresh, Markdown safety, and version diagnostics.
- Runs the frontend image as a non-root user and validates its installed dependency tree.

## [0.32.0] - 2026-08-04

### Live evaluation governance

- Adds explicit replay-live and provider-smoke controls with consent, case,
  and cost budgets.
- Renders tool arguments, outputs, provider/source identity, latency,
  deterministic criteria, Judge evidence, model tokens, and cost source.
- Adds persisted live-run history and run-aware polling for long evaluations.
- Loads backend lane capabilities so test-only fake evaluation is not exposed
  by a normal development API.
- Distinguishes completed, failed, skipped, and budget-exhausted states without
  false-green status.
- Adds complete English and Chinese evaluation copy.
- Adds Playwright coverage and curated screenshots for deterministic,
  fake-live quality/cost, and budget-exhaustion scenarios.

## [0.31.0] - 2026-08-03

### Evaluation governance dashboard

- Adds a local Evaluation navigation tab and deterministic suite runner.
- Displays quality, safety, latency, cost, and no-live-model gate evidence.
- Shows evaluated prompt versions and deterministic model routes.
- Retains case-level failures even when aggregate gates pass.
- Adds bilingual copy and real-browser screenshot evidence.

## [0.30.0] - 2026-07-30

### Synchronized chart volume overlay

- Adds a Lightweight Charts histogram series on an independent bottom scale.
- Uses the same converted timestamps for price and volume bars.
- Distinguishes up, down, pre-market, post-market, and closed-session volume.
- Preserves the chart instance while date-range and interval queries refetch.
- Reads tooltip volume from the exact histogram point instead of a daily map.
- Adds unit and Playwright coverage with curated browser screenshots.

## [0.29.0] - 2026-07-28

### Chart and technical-analysis date ranges

- Added an accessible date range picker with presets, Apply, and Reset.
- Applies one validated range to chart, Fibonacci, and Stochastic requests.
- Keeps controls available when a valid range contains no bars.
- Uses symbol-scoped market calendars and safe legacy intraday defaults.
- Persists and restores ranges through Mongo-backed chat UI state.
- Added real-browser request, persistence, recovery, and screenshot evidence.

## [0.28.1] - 2026-07-21

### Idempotent chat requests

- Sends a client-generated request ID with every chat request.
- Supports caller-owned IDs for network retry and duplicate-request tests.
- Deduplicates envelopes by stream identity while supporting older schema
  `1.0` envelopes without `stream_id`.
- Restores the persisted chat ID when a completed request is replayed.

## [0.28.0] - 2026-07-21

### Sequenced agent events

- Added typed schema `1.0` agent event envelopes.
- Unwraps canonical envelopes into existing chat callbacks during migration.
- Deduplicates repeated or lower sequence events per run.
- Preserves legacy fixtures and current Direct, ReAct, Deep, tool, and
  clarification UI behavior.
- Added real browser proof for ordered Direct, tool, and research events.

## [0.27.1] - 2026-07-20

### Terminal lifecycle race handling

- Preserves completed responses when a transport error or Abort arrives after
  the authoritative completed run state.
- Clears actionable clarification cards when the run fails or is cancelled.
- Suppresses persisted clarification cards for terminal messages during
  reload.
- Added deterministic lifecycle browser coverage for Direct completion and
  Deep clarification restoration.

## [0.27.0] - 2026-07-20

### Durable run visibility

- Displays the durable run ID, status, execution mode, and route metadata for
  the active response.
- Restores the newest authoritative run after chat reload.
- Falls back to terminal assistant metadata for pre-migration chats and empty
  or unavailable run API results.
- Prevents a late Abort signal from replacing an already completed run badge.
- Added real-Mongo Playwright proof for running, completion, and reload
  restoration.

## [0.26.1] - 2026-07-17

### Streaming mode transparency

- Displays whether the response is a live model stream or buffered output.
- Resets the mode for each request, new chat, and selected chat.
- Preserves live progress indicators independently from final answer delivery.
- Added browser proof for partial model tokens and buffered ReAct responses.

## [0.26.0] - 2026-07-17

### Agent Stop and cancelled state

- Added a working Stop button for active chat streams.
- Keeps pending state stable when a new chat ID is assigned.
- Settles aborted mutations and re-enables the composer.
- Shows cancelled tool and Deep states without rendering an error.
- Restores persisted cancelled assistant messages after reload.
- Added browser evidence that Stop cancels backend and child work.

## [0.25.3] - 2026-07-17

### Watchlist timestamp refresh

- Updates the analyzed watchlist row immediately from the persisted timestamp
  returned by the mutation.
- Awaits React Query invalidation so MongoDB remains authoritative.
- Treats failed analysis results as errors instead of success-shaped responses.
- Added stable Watchlist selectors and Playwright proof across browser reload.

## [0.25.2] - 2026-07-17

### Deep Research context E2E

- Added a dedicated real frontend/backend Deep-context Playwright profile.
- Isolates the UAW-003 runner from unrelated E2E services and allows enough
  test-level time for three streamed turns plus browser reload.
- Covers prior-thesis challenge, horizon/risk retention, browser reload, and
  persisted context metadata.
- Curated four screenshot artifacts under
  `docs/features/assets/uaw-003/`.
- Prevents ordinary regression runs from overwriting curated screenshot
  evidence unless `UPDATE_E2E_EVIDENCE=true`.

## [0.25.1] - 2026-07-16

### Restored-chat state synchronization

- Binds the selected chat ID before asynchronously restoring messages.
- Disables the composer during restoration so a follow-up cannot accidentally
  create a new chat with `chat_id=null`.
- Ignores Playwright reports and test results in the Vite polling watcher,
  preventing browser tests from being reloaded by their own artifacts.
- Added two-phase Playwright coverage for multi-turn context, browser reload,
  repeated identical turns, and backend restart continuity.

## [0.25.0] - 2026-07-15

### Deep-research symbol clarification

- Added a structured clarification card for ambiguous or missing stock
  symbols.
- Candidate selection updates chart context and prepares an explicit follow-up
  without automatically submitting a duplicate research request.
- Persisted clarification metadata is restored with chat history.
- Added stable browser selectors for chat, symbol selection, errors, and the
  Deep Agent accordion.
- Added an official Playwright harness, Docker Compose E2E profile, mocked SSE
  browser tests, and a real frontend-to-backend safety scenario.
- Added four curated Playwright screenshots under
  `docs/features/assets/uaw-001/`.

## [0.24.0] - 2026-07-15

### Automatic chat flow selection

- Removed the Assistant/Agent/Deep picker and per-chat mode lock.
- Stopped creating empty chats when a stock symbol is selected; chats are now
  created by the first persisted message.
- Added an automatic-routing badge showing the selected flow and localized
  reason for every user turn.
- Always subscribes to deep-agent lifecycle events so an automatically selected
  deep flow renders its accordion correctly.
- Persists and restores `route_selected` metadata alongside deep events.
- Rewrote the welcome message and Help modal around automatic flow selection.

## [0.23.0] - 2026-07-13

### Pure-local UI and runtime cleanup

- Removed fake authentication tokens, authorization headers, admin gates, and
  the unused auth translation namespace.
- Removed the misleading model/credit settings UI and the obsolete
  `/api/models` client surface; Agent mode selection remains available.
- Removed the unused React Router dependency, dead Nginx production image,
  placeholder tests, obsolete credit strings, and one-off browser probes.
- Replaced the Kubernetes CronJob panel with a local manual analysis runner.
- Simplified the health dashboard to real local database metrics.
- Updated current documentation and validated TypeScript, ESLint, and the full
  Vitest suite.

## [0.22.12] - 2026-05-15

### Code slimming: collapse authStorage stub, drop tokenRefresh

Companion to backend 0.29.4. The fork's real auth was removed long ago; the frontend kept ~150 lines of stub flow code (`sendVerificationCode`, `verifyCodeAndLogin`, `registerUser`, `loginWithPassword`, `resetPassword`, `getCurrentUser`, `refreshAccessToken`, `logout`, `logoutAll`) plus a `tokenRefresh.ts` helper that all immediately returned `null` or the literal `"local"`. None had any live caller.

- **`services/authService.ts`** — rewrote from 156 lines to ~16. `authStorage` now exposes only `getAccessToken(): string | null` returning the literal `"local"` (the backend `require_admin` is a no-op but consumers still attach `Authorization: Bearer local`). Removed all stub flow exports + `User`/`LoginResponse`/`SendCodeResponse` types.
- **`services/tokenRefresh.ts` deleted** — all three exports (`refreshTokenIfNeeded`, `performTokenRefresh`, `retryWithRefreshToken`) returned `null` or unchanged config.
- **`services/api.ts`** — removed the unused request interceptor that proactively called `refreshTokenIfNeeded`, the response interceptor's 401 retry block, and the streaming function's 401 retry path.
- **`components/portfolio/CronController.tsx`** — `authStorage.getToken()` → `authStorage.getAccessToken()` to match the slimmed shape (the only caller of the old name).
- **`pages/PortfolioDashboard.tsx`** — replaced `authStorage.getUser()?.is_admin` admin gate with a constant `true` since this is a single-user local fork. Dropped the now-unused `authStorage` import.

`tsc --noEmit` non-test error count is unchanged (34 → 34); the two new errors introduced by the slim are fixed in this same change.

## [0.22.11] - 2026-05-12

### Skip /api/translate when the source text is already the target language (no faded Chinese)

`useTranslated` previously fired `/api/translate` whenever the active locale was `zh-CN`, the `text` argument was non-empty, and no `precomputed` value was supplied — regardless of whether `text` itself was already Chinese. This produced a visible bug on the Portfolio analysis history: legacy decisions (Phase 1 era when output was still zh) and freshly-repaired rows (where `repair_inverted_zh.py` copied the CJK base into the `_zh` slot but left the base intact) rendered their Chinese text at opacity 0.7 — the "translating" placeholder style — while the hook waited on a useless round-trip to translate Chinese into Chinese.

- **`useTranslated`** — added `alreadyTargetLang = isZh && looksTranslated(text, lang)` short-circuit between the precomputed branch and the network branch. Returns `{ text, isLoading: false, isTranslated: true }` so `<Translated />` skips the opacity dip and the `data-translating` attribute.
- **`__tests__/useTranslated.test.ts`** — regression test asserting that a pure-Chinese `text` under `zh-CN` returns immediately, `isLoading=false`, and never calls `translateBatch`.

Bumps frontend 0.22.10 → 0.22.11.

## [0.22.10] - 2026-05-11

### Defensive guard: ignore non-CJK content in `_zh` precomputed fields (no English flash)

A backend regression in DashScope reverse-translation can land English text into fields like `full_research_zh` and `reasoning_zh`. `useTranslated` previously short-circuited on any non-empty `precomputed` value and rendered that string as-is, so users on the zh-CN UI briefly saw the English original. Per `feedback_translation_no_english_flash.md` we never want English to flash under a zh-CN locale.

- **New `frontend/src/utils/i18n/looksTranslated.ts` helper** — pure function `looksTranslated(text, targetLang)` that, when `targetLang` starts with `"zh"`, requires either ≥3 CJK characters (BMP U+4E00–U+9FFF and Extension A U+3400–U+4DBF) or ≥1% CJK ratio of non-space characters. Empty/whitespace returns false. Non-`zh` targets pass through (no guard yet — future work).
- **`<Translated />` component** — calls `looksTranslated(precomputed, i18n.language)`; when the check fails the precomputed value is replaced with `null` and `useTranslated` runs the lazy translation path on the base English instead. The `data-translating="true"` attribute + opacity dip continue to render during the lazy round-trip, preserving the no-flash e2e contract.
- **`ResearchBody` in `DecisionTracker.tsx`** — same guard wrapping `useTranslated`, with `data-translating="true"` now exposed on the markdown wrapper for the e2e regression spec.
- **12 vitest unit tests** in `src/utils/i18n/__tests__/looksTranslated.test.ts` cover all-Chinese, all-English, mixed-but-above-1%, single CJK char buried in 1000-char English doc, 3+ CJK in short text, empty/whitespace, null/undefined, Extension A, and zh-Hant target. All pass alongside the existing `useTranslated` suite.

Bumps frontend 0.22.9 → 0.22.10.

## [0.22.9] - 2026-05-11

### Chart panel UX: hide K8s mock, fix Enter race, friendly error messages

Three independent fixes around the platform tab's right-side trading chart and the system-health page surfaced while testing the chart panel end-to-end (the underlying data-source issue is in backend 0.29.0).

- **`SymbolSearch.tsx` — Enter once, not twice**: typing a symbol and pressing Enter used to do nothing on the first press (it kicked off `performSearch`; results arrived async; isOpen was still false in the keydown handler) and only selected on the second Enter. `performSearch` now takes an `autoSelectOnReady` flag — when set, the response callback auto-selects the top high-confidence match — and the Enter handler + the inline "Enter" button both pass `true`, so one Enter goes from typing → search → chart load. The Enter handler also no longer requires `isOpen` to be true; if `results.length > 0` it selects regardless.
- **`ChartPanel.tsx` — friendly error mapping**: error toasts on the chart panel previously surfaced raw backend strings like `No daily data for symbol: NVDA. Keys: ['Information']` (the Alpha Vantage rate-limit upsell payload bleeding through). New `friendlyChartError()` helper translates known backend patterns (the AV "Information" payload, "No X data" messages, timeouts, 429s) into Chinese user-facing copy. The literal backend string is still shown as fallback for unrecognized errors so we don't mask real problems.
- **`HealthPage.tsx` — drop K8s mock data block**: the system-health page was serving a hard-coded "Pod Resource Usage / Node Resource Usage" mock with `kube-system` style names like `aks-nodepool1-12345678-vmss000000` whenever `metrics.kubernetes_available === false` (which is always, in this local-only fork). Removed the mock data constants, the injection at fetch time, and the two JSX blocks. The `(Mock Data - Local Dev)` orange header tag is gone too. The "Kubernetes metrics unavailable — showing mock data" warning is replaced with a neutral "Local mode — Kubernetes pod/node metrics not applicable" line, and the page now surfaces only the data that actually exists locally (Database Overview + Collections table).

## [0.22.8] - 2026-05-09

### Added — Wave 3 (W3.7 ResearchPanel footnote rendering)

- **W3.7 thesis bullets render bracketed source-IDs as superscript chips + bottom Sources list** — `ResearchPanel` now parses each thesis bullet for the `[FH-Q-AAPL-2026-05-09]` / `[AV-OV-NVDA-2025-09-30]` / `[YF-CF-MSFT-2025-12-31]` / `[FH-N-AMZN-2026-05-08]` / `[FH-INS-TSLA-2026-05-07]` style tokens that the W3.6 prompt teaches the LLM to emit, replaces each inline token with a numeric `[1]` / `[2]` / `[3]` superscript chip, and renders the unique-id list as a "Sources" block at the bottom of the panel (one numbered line per id with `Provider · field · symbol · asof YYYY-MM-DD` resolved from a small in-component label table for `FH→Finnhub`, `AV→Alpha Vantage`, `YF→yfinance`, `Q→quote`, `OV→company overview`, `CF→cash flow`, `BS→balance sheet`, `EAR→earnings`, `INS→insider`, `N→news`).
- **`extractFootnotes()` + `parseSourceId()` exported as pure functions** — the regex (`SOURCE_ID_PATTERN`), bullet-segmentation (`extractFootnotes`), and id-parsing (`parseSourceId`) all live next to the component and ship under named exports so the W3.12 e2e doesn't have to rebuild them. Indexing semantics: 1-based, citation-order, deduped (a repeated id across bullets always gets the same superscript number, never a fresh one).
- **No backend changes; data already lives on `metadata.thesis: string[]`** — the W2.11 persistence path already round-trips thesis bullets through `PortfolioOrder.metadata`, so this commit is purely a render-layer change. Pre-W3.6 thesis bullets without bracketed tokens render as plain text (no chips, no Sources block) — full back-compat with old decisions.
- **12 vitest unit tests** in `__tests__/ResearchPanel.footnotes.test.ts`: regex matches each W3.x prefix family + ignores look-alike text (`[1]`, `[hello]`, lowercase-symbol, slash-date); `extractFootnotes` covers single-token, multi-token-per-bullet, sequential indexing across bullets, dedup of repeated ids, leading-token bullet (text after the ref), empty thesis array; `parseSourceId` covers each prefix family + dotted symbols (`BRK.B`) + null on malformed shapes. Tests are pure-function — full DOM rendering is covered by the upcoming W3.12 e2e (`e2e_source_footnote.py`).

Bumps frontend 0.22.7 → 0.22.8.

## [0.22.7] - 2026-05-08

### Fixed

- **Watchlist Analyze Now no longer flips to "failed" purely on timeout (bug #2)** — the per-row `Analyze Now` button hits the legacy synchronous `/api/watchlist/analyze?symbol=X` route, which can take 40-60s for a real LLM run. The shared `apiClient` defaults to a 30s timeout, so axios was aborting and the UI was rendering the row as failed even though the backend was still running and would return a 202 success ~20s later. Bumped this single call's timeout to 120s via a per-request `{ timeout: 120000 }` override in `services/watchlistApi.ts::triggerWatchlistAnalysis` (both the per-symbol and batch no-symbol path). Default client config left untouched — only this call is wide. The button keeps its existing "Analyzing…" spinner for the full window. This is a stop-gap until W2.2 rewires the route to a background task; the override should go away then.

## [0.22.6] - 2026-05-08

### Fixed

- **HoldingFormModal closes when text-selection drag exits the card** — clicking "添加持股" / "Add Holding" opened the modal, but selecting text inside an input by holding mousedown and dragging the cursor outside the white card caused the whole modal to disappear (and any half-typed values were lost). Root cause: backdrop had `onClick={onClose}` and the inner card had `onClick={(e) => e.stopPropagation()}`, but `onClick` fires on `mouseup` against `e.target` — for a drag that ends on the backdrop, `e.target` is the backdrop and `stopPropagation` on the card never sees the event. Switched to a `mousedown` + `mouseup` pair on the backdrop that records whether the press _started_ on the backdrop (`backdropMouseDownRef`) and only closes when both events landed there. Verified in headless Chromium (`e2e_holding_modal_drag.py`): drag-out preserves both the open modal and the typed `12345`, while a true backdrop click still closes. Removed two pre-existing `jsx-a11y/click-events-have-key-events` ESLint errors as a side effect.

## [0.22.5] - 2026-05-08

### Added — Stock Agent Upgrade Wave 2 visual surface

Companion to backend v0.27.5 (PRD `docs/archive/STOCK_AGENT_UPGRADE_PRD.md`).

- **W2.11 ResearchPanel** (`components/portfolio/ResearchPanel.tsx`) — new component rendered inside the DecisionTracker expanded row. Renders five optional structured-research sections when present:
  - **Thesis** — 3 numbered bullets
  - **Valuation triangulation** — table of method × value × note
  - **Price target** — value + horizon_days + method
  - **Scenarios** — bull/base/bear table; warns visibly when probability sum drifts > 0.02 from 1.0 (`data-testid=scenarios-prob-warning`)
  - **Catalysts** — list of event + eta_window
  - **Risks** — 3 ranked numbered list
    Plus a row of derivation chips (ƒ entry / ƒ stop / ƒ target / ƒ size) with hover tooltip showing `formula(inputs) = value`. Returns null when none of the optional blocks are present (back-compat with pre-W2.7 decisions).

E2E `e2e_research_panel.py`: 3-row mock (FULL / BAD_PROB / BARE) — VERDICT PASS.

## [0.22.4] - 2026-05-08

### Added — Stock Agent Upgrade Wave 1 visual surface

Companion to backend v0.27.4 (PRD `docs/archive/STOCK_AGENT_UPGRADE_PRD.md`).

- **W1.3 IntentBadge** (`components/portfolio/IntentBadge.tsx`) — direction-aware chip next to SideBadge so a SELL is visibly disambiguated: 平多 (slate) / 做空 (rose) / 建多 (emerald) / 平空 (slate). DecisionTracker also renders amber "⚠ 几何" chip for legacy migrated rows where `metadata.legacy_short_geometry === true`.
- **W1.11 Global disclaimer** — App.tsx footer adds persistent watermark "🤖 AI-generated · Not investment advice. Verify all data and consult a licensed advisor before executing any trade." Visible on every page (Chat / Portfolio / Insights / Health). Tagged `data-testid="ai-disclaimer"`.
- **W1.12 data_quality chip** — DecisionTracker renders gray 📉 数据降级 chip when `metadata.data_quality.degraded_fields` is non-empty. Hover tooltip lists the actual degraded field bullets so the user knows exactly which signal isn't trustworthy.

E2E coverage (`e2e_intent_disclaimer.py`, `e2e_disclaimer.py`, `e2e_data_quality.py`) all PASS.

## [0.22.3] - 2026-05-07

### Added

- **feat(watchlist): 价格 stale 指示** — 配套 backend v0.27.3。`WatchlistPanel` 的价格旁边，若 `last_price_update` 距今超过 5 分钟，显示灰色 `formatTimeAgo` 标签（如 "42m ago"），鼠标悬停 tooltip 解释"最新报价获取失败，显示的是上次成功拉取的价格"。新鲜价格仍像之前一样无标签。
  - `frontend/src/components/portfolio/WatchlistPanel.tsx`：在 `current_price` span 后插条件渲染 stale span
  - `frontend/public/locales/{zh-CN,en}/portfolio.json`：新增 `watchlistPanel.staleQuoteTooltip` key
  - e2e（`e2e_watchlist_stale.py`）：mock `/api/watchlist` 注入 FRESH (now) + STALE (42 min ago) 两行 → STALE 行可见 `42m ago` + FRESH 无 → VERDICT PASS

## [0.22.2] - 2026-05-07

### Fixed

- **fix(sidebar): portfolio chat preview 用 content_zh 而不是 content** — 配套 backend v0.27.2。`usePortfolioChats` 转 backend chat → 前端 Chat 时之前丢字段：`last_message_preview` 直接读 `messages[last].content`（英文原文），且没填 `last_message_preview_zh`。结果 ChatListItem 里 `<Translated precomputed={chat.last_message_preview_zh ?? null}>` 永远拿到 null → 每条 sidebar item 都现场调一次 `/api/translate`。
  - `usePortfolioChats.ts` 的 `Message` 接口加 `content_zh?: string | null` 字段
  - 转换时 `last_message_preview = content.substring(0, 100)`、`last_message_preview_zh = content_zh ? content_zh.substring(0, 100) : null`
  - 后端 v0.27.2 修了脏数据后，绝大多数 message 现在 `content_zh` 是真翻译，sidebar preview 直接用 precomputed → 省掉 N 次 `/api/translate` 网络往返
  - e2e 验证：sidebar 0 英文 marker、3 中文 marker
  - title 字段保持现状：后端 chat-history endpoint 没返回 `title_zh`，title 模板已经渲染中文，依赖 ChatListItem 现有 `<Translated>` 兜底

## [0.22.1] - 2026-05-07

### Added

- **feat(holdings/watchlist): 价格旁显示"盘前 / 盘后 / 已收盘"标签** — 配套 backend v0.27.1，让用户一眼看出当前显示的不是 RTH 实时价。
  - 新增 `frontend/src/components/common/SessionBadge.tsx`：根据 `last_session` 渲染小号 pill —— `pre` → 琥珀色"盘前"，`post` → 靛紫色"盘后"，`closed` → 板岩灰"已收盘"，`regular` / null → 不渲染
  - PortfolioSummaryTable 表头 latest chip 和 Current 列价格旁、WatchlistPanel 价格旁全部改用 SessionBadge，移除原先散落的 inline 翻译逻辑
  - zh-CN portfolio.json：closed 文案 `休市` → `已收盘`，与新 badge 文案统一
  - DTO 复用现有 `last_session: "pre" | "regular" | "post" | "closed" | null`（v0.20.0 已加），SessionBadge 的 prop 仍叫 `session`，调用方传 `item.last_session` 解耦命名
  - 新增 `e2e_session_badge.py`（Playwright），用 `page.route` 拦截 holdings/watchlist API mock 4 种 session，断言对应 zh 文本与 `[data-testid=session-badge][data-session=X]` 出现/缺席

## [0.22.0] - 2026-05-07

### Added

- **feat(holdings/watchlist): 显示今日涨幅** — 配套 backend v0.27.0：
  - `Holding` / `WatchlistItem` 类型都加 `day_change_percent: number | null`
  - PortfolioSummaryTable 在 Current 和 Market Value 之间多一列 "Day %"，正数绿色 +X.XX%、负数红色 -X.XX%、null 灰色 -
  - WatchlistPanel 行同上，紧挨价格显示，不占额外行高
  - tfoot colSpan 从 4 调到 5（Symbol/Qty/Avg/Current/**Day%** = 5 列归 TOTAL）

## [0.21.0] - 2026-05-07

### Removed

- **change(portfolio-chart): PortfolioChart 组件 + 1D/1M/1Y/All 时段按钮 + Refresh 按钮 + 分析 marker modal 全删** — 配套 backend v0.26.0。Dashboard 主区现在是：portfolio value header → holdings 表 → settings/analysis → watchlist。屏幕利用率高了一档，holdings 表自己就够看
  - 删 `PortfolioChart.tsx`、`usePortfolioHistory` hook、`getPortfolioHistory` API、`PortfolioHistoryResponse`/`PortfolioHistoryDataPoint`/`AnalysisMarker`/`OrderMarker` 类型
  - `currentValue` 现在直接读 `summary.total_market_value`（之前 fallback 链优先 `historyData.current_value`）

## [0.20.0] - 2026-05-06

### Added

- **feat(watchlist): 每行显示现价 + session chip + 单股"分析"按钮**：
  - WatchlistItem 类型加 `current_price` / `last_price_update` / `last_session` (依赖 backend v0.25.0 enrichment)
  - 行渲染：`SYMBOL  $XXX.XX  [盘后]` 一行展示，session 非 regular 才显示橙色 chip
  - 每行 "Analyze Now" 按钮 — `useTriggerWatchlistAnalysis(symbol)` 透传，调 `POST /api/watchlist/analyze?symbol=BE` 跑单股；`analyzingSymbol` 本地 state 让只有当前行显示 spinner，批量按钮也复用

### Changed

- **change(refresh-prices): "Refresh Prices" 顺手 invalidate watchlist** — 之前只刷 holdings + summary 两张缓存。Watchlist 行的 enrichment 走 backend GET，invalidate 强制重抓让两张表的价显示对得上

## [0.19.0] - 2026-05-06

### Added

- **feat(ui): 持仓表头部加 session chip** — "Last updated: HH:MM · N ago" 后面跟一个橙色小标签：`盘前` / `盘后` / `休市`。RTH 时段和老数据（`last_session=null`）都不显示。提醒用户当前看到的 `current_price` / P/L 来自延长交易时段的成交，可能跟开盘价跳空。
  - `Holding` 类型加 `last_session: "pre"|"regular"|"post"|"closed"|null`
  - `pickLatestPriceUpdate` 现在返回 `{date, session}`（取 max-timestamp 那一行的 session 一起带出来，保证 chip 显示的 session 跟时间戳是同一行）
  - 新增 i18n keys `portfolio:session.{pre,post,closed}`（intentionally 没有 `regular` 键，因为 RTH 不显示）

### Notes

- 数据来源依赖 backend v0.24.0 — 老 backend 不会返回 `last_session` 字段，前端 `?? null` 兜底，chip 隐藏

## [0.18.1] - 2026-05-06

### Changed

- **chore(default-tab): App 启动后直接落到"投资组合"** — 之前默认 Market Insights，但日常使用主路径就是 PortfolioDashboard，每次手动切一下太啰嗦。e2e 脚本同步去掉 nav 点击步骤。

### Added

- `e2e_resize_columns.py` — Playwright 验证左右两列可拖拽 + 宽度持久化到 localStorage。

## [0.18.0] - 2026-05-06

### Added

- **feat(portfolio): 持仓表头部新增 "Last updated: HH:MM · N ago" 全局时间戳** — 取所有 holding 的 `last_price_update` 最大值，按 zh-CN 走 Asia/Shanghai 渲染绝对时间，旁边再带相对老化（s/m/h/d ago）。每分钟 tick 一次自动刷新相对时间，不需要重新拉数据。
- **feat(portfolio): 触发拉股价的两个动作完成后，自动刷新持仓 + 时间戳**：
  - **(A) Phase 2 持仓分析跑完** → `onRunComplete` 现在除了 invalidate `decisions` 还顺手 `refreshHoldingPrices.mutate()`，把所有 holding 的 `current_price` / `last_price_update` 重抓一遍写回 mongo。**重点**：`onRunComplete` 必须 `useCallback` 包起来 + 把 `refreshMut.mutate` 提到稳定引用，否则 `AnalysisButtons` 里的 `useEffect([..., onRunComplete])` 会被每次重渲染时新生成的 inline closure 触发 → mutate → isPending 变化 → 父组件再渲 → 新闭包 → 无限循环（`Maximum update depth exceeded`）。React Query v5 的 `mutate()` 函数引用是稳定的，但包它的 mutation 对象不稳定，所以必须从 mutation 里把 `mutate` 解构出来作为 useCallback 依赖。
  - **(C) PATCH /holdings/{id}** 编辑数量或均价 → 后端走 `_enrich_with_quote(persist=True)`，前端直接看到新的 `current_price` 和 `last_updated` 时间。

### Fixed

- **fix(holdings-time): 时间戳显示从 UTC 改回北京时间** — 之前 `formatTime` 接到的 `new Date(iso)` 因为后端 ISO 不带时区后缀，被 JS 当本地时间解析（看着像没换算）。后端 v0.23.0 修了序列化加 `Z` 后缀，前端这边不需要改代码，直接 `formatTime(date, i18n.language, {hour:'2-digit', minute:'2-digit'})` 就能拿到 `11:40` 而不是 `03:40`。

## [0.17.0] - 2026-05-06

### Added

- **feat(decision-tracker): Mark Executed UI——把 LLM 建议链跟实际成交链接通** — DecisionTracker 表格右侧多一列 `Action`，逻辑分三态：(1) `status=suggested` 的 BUY/SELL → 蓝色 `Mark Executed` 按钮；(2) `status=filled` → 绿色 `✓ @ $X.XX` chip 带 `Executed YYYY-MM-DD HH:MM` tooltip；(3) HOLD/signal 类的行 → 不显示按钮（HOLD 没东西可执行，per PRD spec）。点 `Mark Executed` 弹 modal：
  - **默认 qty**：BUY 走 `floor(cash_balance * position_size_percent / 100 / entry_price)`、SELL 走当前 holding qty（找不到就 fallback 到 1）
  - **默认 price**：LLM 给的 `metadata.entry_price`，没有时退回 `decision_price`
  - **Total 行实时计算**：显示成交金额 + 提示 cash 会增减多少
  - **错误展示**：mutation 报错时 modal 内 inline 红框显示，比 toast 容易和操作上下文对齐
  - **cash_warning 弹 alert**：如果 BUY 后 cash_balance 变负数，后端返 `cash_warning`，前端用 `window.alert` 提示（per PRD：允许负数但显眼提醒）
  - 模态背景 `onMouseDown + e.target===e.currentTarget` 关闭，避免拖选文本不小心关 modal（沿用 v0.11.7 AddTransactionModal 的约定）
- **feat(history-titles): 分析历史卡片中文分类前缀** — 后端 `chat-history` 返回的 title 现在直接带 `持仓分析` / `今日推荐` / `个股分析` 前缀，前端不需要任何改动就能展示。同一时间段内一眼能区分三种来源，之前所有卡片都是 `Analysis · symbols · time` 没法分

### Added (hooks)

- `useMarkOrderExecuted()`（`hooks/useDecisions.ts`）：包 `POST /api/portfolio/orders/{id}/mark-executed`，成功后级联 invalidate `["decisions"]` / `["portfolio-settings"]` / `["holdings"]` / `["user-transactions"]` 四张缓存，让 DecisionTracker、SettingsPanel cash 显示、Holdings 表三处自动刷新
- `DecisionRow` 接口扩展 `filled_qty` / `filled_avg_price` / `filled_at` / `user_transaction_id` 四个字段，用来渲染状态 chip 和点回 transaction 详情（后续）

## [0.16.4] - 2026-05-06

### Fixed

- **fix(vite): Windows Docker 下 HMR 失效** — `vite.config.ts` 的 `server.watch` 加 `usePolling: true` + `interval: 1000`。根因：Windows 主机 + Docker bind mount 下，主机端文件改动不会在容器里触发 inotify 事件——文件**内容是同步过来的**（容器 grep 立刻能看到新内容），但 Vite 的 chokidar watcher 收不到事件，于是 HMR 默默失效，每次改前端代码都要手动 `docker compose restart frontend`。开 polling 让 watcher 每秒 stat 一次文件，绕过 inotify。代价：watcher 进程持续占 ~2-3% CPU。表象记录：v0.16.3 改完 `<ResearchBody>` 之后浏览器还在显示 raw markdown，因为 Vite 完全没察觉文件变了——bundle 还是旧的。

## [0.16.3] - 2026-05-05

### Fixed

- **fix(decision-tracker): Full Research 弹窗按 markdown 渲染，不再显示 raw `#` `**` `-`字符** — 之前 modal body 用`<Translated text={...} as="div">`配合`whitespace-pre-wrap`，等于把 markdown 当纯文本贴出来，所有标题/列表/粗体/表格全是源码字符。新增内联 `<ResearchBody>`组件，把`useTranslated`hook 的输出（precomputed 中文 → 直出，否则走`/api/translate`兜底）喂给`react-markdown`+`remark-gfm`，components map 抄 `ChatMessages.tsx`的精简版（h1-h3、p、ul/ol/li、strong/em、code/pre、blockquote、table/th/td、hr、a）。modal 容器去掉`whitespace-pre-wrap`/`font-sans`（会跟 markdown 渲染冲突），保留 `leading-relaxed`让段落有呼吸感。翻译进行中`opacity 0.7`的 loading 提示从`<Translated>`迁到`<ResearchBody>` 内层 div 上，行为一致。

## [0.16.2] - 2026-05-05

### Changed

- **change(decision-tracker): Full Research 弹窗也走 `precomputed=` 通道** — 配套 backend v0.21.3：`hooks/useDecisions.ts` 的 `DecisionMetadata` 加 `full_research_zh?: string | null`；`components/portfolio/DecisionTracker.tsx` 的 `ResearchModalState` 加 `text_zh` 字段，"View Full Research" 按钮 `onClick` 把 `d.metadata?.full_research_zh` 一起带进 modal state，modal 里 `<Translated text={researchModal.text} as="div" precomputed={researchModal.text_zh ?? null} />` 直接用后端写入时存好的中文，停掉 zh-CN 模式下 12-15 秒的 `/api/translate` 实时调用和灰色 loading 状态。后端没写 `full_research_zh`（旧行/翻译失败）时 fallback 到 lazy 翻译路径，行为兼容。

## [0.16.1] - 2026-05-05

### Changed

- **change(decision-tracker): reasoning 走 `precomputed=` 通道，不再现调 `/api/translate`** — 配套 backend v0.21.2：`hooks/useDecisions.ts` 的 `DecisionMetadata` 加 `reasoning_zh?: string | null`；`components/portfolio/DecisionTracker.tsx` 把 `<Translated text={reasoning} />` 换成 `<Translated text={reasoning} precomputed={(d.metadata?.reasoning_zh as string | null) ?? null} />`，AI Reasoning 展开行第一次渲染就直接拿后端写入时存好的中文，省掉 zh-CN locale 下的实时 LLM 翻译。后端没写 `reasoning_zh`（旧行/翻译失败）时 `precomputed=null`，回落到原有的 lazy 翻译路径，行为兼容。

## [0.16.0] - 2026-05-05

### Added

- **feat(decision-tracker): Entry / Stop / Target 三列上桌** — 配套 backend v0.20.6：`hooks/useDecisions.ts` 的 `DecisionMetadata` 加 `entry_price` / `stop_loss` / `take_profit` 三个 `number | null` 字段。`components/portfolio/DecisionTracker.tsx` 表头从 10 列扩到 13 列，新加 Entry / Stop / Target 三列：Entry 中性灰、Stop 红字（止损=亏，配色暗示）、Target 绿字（止盈=赢），数字用 `font-mono text-xs` 保证对齐。展开 reasoning 行的 `colSpan` 从 9 跟着升到 12，"show earlier decisions" 按钮的 `colSpan` 也同步。空值显示 `—` 而不是 `$NaN`。

## [0.15.2] - 2026-05-05

### Fixed

- **fix(time): 「分析历史」卡片标题时间按语言渲染** — 配套 backend v0.20.5：后端 `card_title` 现在嵌入完整 ISO 而不是 raw `HH:MM`，前端 `ChatListItem` 用 `Translated` 的 `render` prop 包一层 `localizeTimestamps`，把 ISO 替换为当前 locale 的 `HH:MM`（zh → Asia/Shanghai 24h；其它 → 浏览器本地）。`localizeTimestamps` 加 `options?: Intl.DateTimeFormatOptions` 第三参数让调用方控制输出粒度（这里只要时分，不要日期）。
- 新加 1 个 `localizeTimestamps` options 测试，245/245 vitest 全过

## [0.15.1] - 2026-05-05

### Fixed

- **fix(time): 聊天 markdown 里的 ISO 时间戳按 UI 语言渲染** — v0.20.3 把后端写出去的 ISO 都改成了 tz-aware（带 `+00:00`），前端组件级别用 `formatTimestamp` 也已经按 locale 转时区。但**报告 markdown 文本里直接拼的 ISO**（后端 `services/formatters/base.py` 的 `**Invoked:** {iso}`、`market.py` 的 `*Data Source: ... | Invoked: {iso}*`、`insights_tools.py` 的 `*Last updated: {iso}*`，以及前端 `analysisFormatters.ts` 自己拼的 `*Last Updated: ...*`）走 ReactMarkdown 渲染时是死字符串，formatTimestamp 救不了——用户在中文界面下看到的还是 UTC 时分。这版加 `localizeTimestamps(text, locale)`：扫描整段 markdown，把每个 ISO 8601（必须带 tz，naive 故意不匹配防误转）替换成当前 locale 对应的友好格式（zh-\* → Asia/Shanghai；其它 → 浏览器本地）。`ChatMessages` 在喂 ReactMarkdown 前过一遍。配套把 `analysisFormatters.ts` 里 `formatFundamentalsResponse` / `formatStochasticResponse` / `formatMarketMoversResponse` 三个 hard-coded `new Date().toLocaleDateString("en-US", ...)` 也改成接 `locale` 参数走 `formatDate` / `formatTimestamp`，调用方 `useAnalysis.ts` 传 `i18n.language`。
  - **正则**：`/\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})\b/g` —— 量词全有界；naive ISO（无 tz）故意不匹配，免得对真·机器本地时间二次错转
  - **不触达**：`ChatListItem` 的相对时间（"3 分钟前"）、`WatchlistPanel` 的 `formatTimeAgo` —— 走自己的相对时间逻辑，不需要走 ISO 替换路径

### Tests

- 新加 4 个 `localizeTimestamps` 测试：markdown 整段替换 zh-CN 把 04:00 UTC 翻成 12:00、纯文本不动、naive ISO 不动、空串短路；244/244 vitest 全过

## [0.15.0] - 2026-05-05

### Added

- **feat(i18n-time): 中文界面时间统一按 UTC+8 (Asia/Shanghai) 渲染** — 后端 `datetime.now(UTC).isoformat()` 写出来的全是 UTC ISO，前端原来散在 11 个组件里直接 `new Date(iso).toLocaleString("en-US", ...)` / `.toLocaleDateString()`，UI 是中文但日期/时分按浏览器本地时区算（比如美国用户跑这个本地 fork，看到的就是美东时间 + 中文文案）。新加 `src/utils/timeFormatter.ts` 一层薄包装，导出 `formatTimestamp(iso, locale, options?)` / `formatDate` / `formatTime`：locale 以 `zh` 开头时把 `timeZone` 强制成 `Asia/Shanghai`，否则交给浏览器默认。`null/undefined/""` 直接短路返空串，`Number.isNaN(date.getTime())` 兜住非法字符串。日历类常量 (`ChatSidebar` 的 `selectedDate` 是 `YYYY-MM-DD`) 显式 `timeZone: "UTC"` 防 TZ rollover。
  - **触达组件**：`ToolMessageWrapper` (tool 调用时间), `ChatMessages` (消息时间), `ChatListItem` / `ChatSidebar` (chat 列表 + 日历 picker), `PortfolioDashboard` (analysis timestamps), `HealthPage` ("Last updated"), `InsightsPage` (category last_updated), `WatchlistPanel` (added_at), `DecisionTracker` (decision created_at — 通过 `locale` prop 传到 `DecisionRows`), `RecentTransactions` (transaction executed_at), `MarketMovers` (lastUpdated)
  - **不触达**：chart 轴标签 / candle tooltip (`useChart.ts`, `ExpandedTrendChart.tsx`) — 走自己的 chart 时间语义，不强加 zh-CN 默认时区；LLM 输出的 markdown 字符串 (`analysisFormatters.ts`) — 由 markdown 翻译管道处理，是另一条路径

### Tests

- 新加 `timeFormatter.test.ts` (7 tests)：UTC 04:00 → 北京 12:00、`timeZone` override 优先于 locale 默认、`null/undefined/""/invalid` 全部空串短路、`Date` 对象直接接受、`formatDate` 跨 UTC midnight 正确翻到北京次日；240/240 vitest 全过

## [0.14.1] - 2026-05-05

### Fixed

- **fix(watchlist): WatchlistPanel「立即分析」按钮 422** — 按钮原来打 `/api/admin/portfolio/trigger-analysis`（Nov 2025 那次重构留下的），但 backend v0.15.0 把这个 endpoint 拆成 `?flow=holdings|picks` 两个流，无 `flow` 参数 422 "Field required"，而且这俩 flow 都不分析 watchlist——holdings 只看持仓，picks 从 S&P/Nasdaq universe 里挑。改回去打专门的 `/api/watchlist/analyze`，名副其实，202 Accepted，后台跑 `WatchlistAnalyzer.run_analysis_cycle(force=True)`。配套更新 `watchlistApi.test.ts` 的 endpoint 断言, 233/233 vitest 全过。

## [0.14.0] - 2026-05-05

### Added — 写入时翻译消费 (UI 不再二次打 `/api/translate`)

后端 v0.20.0 把 `_zh` 翻译做成写入时的 sibling 字段。前端这边消费它：

- **`hooks/useTranslated.ts`** — 新加 `Options.precomputed?: string | null`。当前语言是 zh-CN 且传入了非空 `precomputed` 时，hook 直接同步返回 `{text: precomputed, isLoading: false, isTranslated: true}`，**不发 `/api/translate` 请求、不查 Redis**。precomputed 缺失（null/空）时退回原来的 lazy fetch 路径。
- **`components/Translated.tsx`** — 透传 `precomputed` 给 hook。
- **`types/api.ts`** — `Message`、`ChatMessage` 加 `content_zh?: string | null`；`Chat` 加 `title_zh?: string | null`、`last_message_preview_zh?: string | null`。
- **`ChatMessages.tsx`** — assistant 消息的整段 markdown 翻译现在以 `content_zh` 为 precomputed source；首次渲染零等待。
- **`ChatListItem.tsx`** — `chat.title` 和 `chat.last_message_preview` 现在用 `<Translated>` 包裹（之前直接 raw 渲染，zh-CN 下侧栏全英），分别拿 `title_zh` / `last_message_preview_zh` 做 precomputed。

### Tests

`useTranslated.test.ts` 新加 3 个 case 覆盖 precomputed 分支（zh-CN + 有 precomputed → 不打网络；zh-CN + null precomputed → 走 fetch；en + 任意 precomputed → 直返原文）。233/233 vitest 测试通过。

## [0.13.0] - 2026-05-05

### Added — Decision Tracker 升级

四件事一起做了:

- **KPI 汇总行** — 表格顶部新增 8 项指标: scored 数、7d/30d/90d 命中率 (BUY 涨/SELL 跌/HOLD ±2% 内为"对")、对应平均 P&L、置信度校准 (≥7 vs ≤5 的命中率对比)。颜色档: ≥60% 绿、45-59% 黄、<45% 红。一眼看出 AI 这段时间到底准不准。Tab/symbol 过滤直接 scope 这一行的统计。
- **按 symbol 折叠历史** — 表格主体改成 `groupBySymbol()`: 同一 symbol 默认只显示最新一条决策, 下方一行 `▶ Show N earlier decisions for SYMBOL` 按钮按需展开整段历史 (newest-first, 视觉缩进 + 浅灰背景)。Reasoning 展开和历史展开是两个独立状态 (`expandedReasoning` vs `expandedHistory`), 互不干扰。能一眼看出"AI 对 NVDA 5 月 BUY → 7 月 HOLD → 9 月 SELL"这种观点演变。
- **SELL P&L 颜色翻转** — 之前 PnlCell 一律绿正红负, 但 SELL 的"跌"才是 AI 对。新加 `decisionWasRight(side, pct)` 三态返回, PnlCell 接收 `side` 后按"决策好坏"上色: SELL -8% 现在显示绿色 (AI 对了), BUY -3% 显示红色 (AI 错了), HOLD ±2% 内显示绿色。tooltip 也明确写 "AI was right/wrong/neutral"。数字本身保留原符号方便看价格方向。
- **Research modal backdrop 拖选不关** — 跟 AddTransactionModal v0.11.7 同款 bug。改 `onClick` 为 `onMouseDown` + `e.target === e.currentTarget`, 拖选超出 modal 边界释放鼠标不再误关。

230/230 vitest 测试通过, 无回归。

## [0.12.1] - 2026-05-05

### Added

- **feat(i18n): 聊天里 LLM 整段 markdown 也走翻译** — Phase 2 的 "📊 Portfolio Trading Decisions" 整段 markdown（标题 + 表格 + 决策说明）原本不经过 `<Translated>`，所以中文 UI 下全英。`ChatMessages.MessageBubble` 现在对 `role === "assistant"` 的整段 `mainContent` 调 `useTranslated`，翻译后再交给 ReactMarkdown 渲染。表格、emoji、ticker、百分比通过 system prompt 规则保留。等待中给容器加 `opacity: 0.7`，无 spinner 不撑布局。

## [0.12.0] - 2026-05-05

### Added — LLM 内容自动翻译

- **`hooks/useTranslated.ts`** — 单段文本翻译 hook。i18n 当前语言以 `en` 开头时直接返回原文不打网络；`zh-CN` 时调 `/api/translate`，TanStack Query 缓存（`staleTime: Infinity`，因为同一段英文翻译永远不变），失败回落原文。返回 `{text, isLoading, isTranslated}`。
- **`components/Translated.tsx`** — 轻包装：`<Translated text={...} as="div" />`。`isLoading` 时给原文加 `opacity: 0.7` 提示，不出 spinner，不撑列表布局。
- **接入点**：
  - `DecisionTracker` 的 AI Reasoning 行内文本 + Full Research modal 正文
  - `ExpandableText`（被 SubAgentSection / DebateSection 复用）— 在组件内部直接调 `useTranslated`，所以 SubAgent resultSummary、Debate Concerns、Defense Summary 三处全部覆盖，零接入面变更
- **测试 5 条**（`hooks/__tests__/useTranslated.test.ts`）：英文 locale 立返不打 API、null/undefined 返空、zh-CN 真调 API 显译文、API 错落回原文、不支持的 locale 不打 API。
- 230/230 frontend 测试全过，无回归。

## [0.11.7] - 2026-05-05

### Fixed

- **fix(AddTransactionModal): 鼠标拖选输入框内容时 modal 误关 + 高亮消失** — Symbol / Quantity / Price 三个框都中招。两个独立的根因叠在一起：
  1. **真凶**：backdrop 用的是 `onClick={onClose}`，拖选时鼠标释放在 modal 外的暗色背景上 → 触发 click → 关掉整个 modal。`stopPropagation` 只挡了内部 click，挡不住"从内部开始、在外部松手"这种跨边界拖动。改成 `onMouseDown` 并要求 `e.target === e.currentTarget`，只有起点和终点都在 backdrop 才关闭。
  2. **附带**：modal 顶层用 `watch("quantity")` / `watch("price")`，每次任意字段输入都触发整个 modal re-render。改用 `useWatch({ control })` 让订阅只影响 effect 内部消费者，父组件不再 re-render，输入手感更稳。同时移除写死为 `false` 的死代码 `totalDirty`。

## [0.11.5] - 2025-12-29

### Fixed

- fix(insights): Smart tooltip positioning in ExpandedTrendChart
  - Tooltip now shows below data point when point is in top 40% of chart area
  - Tooltip shows above data point when in lower 60% of chart area
  - Added `overflow: visible` to SVG element to prevent clipping
  - Added `overflow-visible` class to chart containers in CompositeScoreCard and MetricCard
  - Fixes tooltip cutoff issue when hovering high-score data points

## [0.11.4] - 2025-12-11

### Added

- feat(portfolio): Analysis Type Filter for Portfolio Chat History
  - Dropdown filter with 3 options: All Types, Individual Analysis, Portfolio Decisions
  - Filters chat history between Phase 1 (individual symbol research) and Phase 2 (portfolio decisions)
  - Created `AnalysisTypeFilter` component with i18n support (EN/ZH-CN)
  - Integrated filter into `ChatSidebar` component for portfolio mode
  - Added i18n keys: `allTypes`, `individual`, `portfolio` in portfolio.json

## [0.11.3] - 2025-12-10

### Added

- feat(portfolio): Sort toggle for analysis history in Portfolio Chat Sidebar
  - Toggle button to switch between "Newest First" and "Oldest First"
  - Messages sorted using `useMemo` for performance
  - Default: Newest first (most recent analyses at top)
  - Added i18n keys: `sortBy`, `newestFirst`, `oldestFirst` (EN/ZH-CN)
- feat(ui): Add ICP registration footer (苏ICP备2025219095号-1) for China compliance

## [0.11.1] - 2025-11-29

### Added

- feat(portfolio): Enhanced RecentTransactions component
  - Status filter dropdown (All/Success/Failed)
  - "Show All" / "Show Less" toggle with scrollable container (max 100 items)
  - Visual distinction for failed orders (red background, alert icon)
  - Error message display for failed orders in styled red box
  - Uses new `/api/portfolio/transactions` endpoint with filtering

### Changed

- Migrated from `/api/portfolio/orders` to `/api/portfolio/transactions` endpoint
- Added i18n translation keys: `filterAll`, `filterSuccess`, `filterFailed`, `showAll`, `showLess`

## [0.11.0] - 2025-11-27

### Fixed

- **Symbol Search Input Sync**: Search input now correctly syncs when switching between chats (Bug #2)
  - Made SymbolSearch a controlled component with `value` prop
  - Input automatically updates to show current chat's symbol
- **Font Size Balance**: Reduced chat message font size for better visual consistency (Bug #9)
  - Changed paragraph and list text from `text-base` to `text-sm`
  - Improves readability and balances with chart panel
- **Help Button Position**: Moved help button from bottom-right to bottom-left (Bug #10)
  - Reduces content obstruction, especially on smaller screens
- **Market Movers Styling**: Removed non-functional hyperlink styling from stock symbols (Bug #11)
  - Symbols now display as plain text to avoid false affordance
  - Fixes user confusion about clickable elements

## [0.10.1] - 2025-11-16

### UX Improvements

- Tool progress cards now flow inline with messages (removed separate stacked area)
- Assistant response always appears after tool execution completes
- Request deduplication: Prevent concurrent agent invocations from rapid button clicks

### Bug Fixes

- Fix assistant message placeholder displacement when tool events inserted
- Add isPending check to prevent duplicate chat submissions

## [0.10.0] - 2025-11-15

### Added

- feat(chat): add real-time tool execution progress display with animated UI components

## [0.8.15] - 2025-11-12

### Fixed

- fix(frontend): standardize API URL env var to VITE_API_URL for ACK deployment
  - Replaced VITE_API_BASE_URL with VITE_API_URL in 5 files
  - Fixes CORS errors for portfolio chat, orders, and watchlist features in ACK
  - Ensures consistent environment variable usage across frontend

## [0.8.14] - 2025-10-31

### Added

- feat(feedback): Add image upload widget with drag & drop

## [0.8.11] - 2025-10-26

### Added

- feat: Agent mode toggle UI (v2 Copilot vs v3 Agent)

## [0.8.0] - 2025-10-10

### Added

- Add admin health dashboard page with database statistics, implement admin-only navigation

## [0.7.7] - 2025-10-08

### Added

- feat(ux): Assistant responses now fill full chat width (removed max-w-3xl and mr-8)
- feat(ux): Consistent, prominent display for analysis content (mimics Gemini layout)

## [0.7.6] - 2025-10-08

### Added

- feat(ux): NEUTRAL Stochastic signal uses yellow text (rgb(255, 215, 0)) on white background
- feat(ux): Completed dynamic color implementation for all signal types (OVERBOUGHT/OVERSOLD/NEUTRAL)

## [0.7.5] - 2025-10-08

### Added

- feat(ux): Stochastic signals now show color indicators (🔴 OVERBOUGHT, 🟢 OVERSOLD, 🟡 NEUTRAL)
- feat(ux): Stochastic signals display meaning in table (e.g., "OVERBOUGHT (Potential Sell Zone)")
- feat(ux): Recent signals show color emojis (🟢 BUY, 🔴 SELL) on independent lines
- feat(ux): Fibonacci analysis uses flexible lists instead of rigid tables
- feat(ux): Fibonacci levels are now collapsible (click to expand) - starts collapsed
- feat(ux): Key trends shown as numbered list (top 3 if available)

## [0.7.4] - 2025-10-08

### Fixed

- fix(ux): Tables now render properly with borders and styling (added table components to ReactMarkdown)
- fix(ux): Removed redundant Summary section from Stochastic analysis (duplicated table data)

## [0.7.3] - 2025-10-08

### Fixed

- fix(ux): Auto-scroll now scrolls to latest user message (like Gemini chat) instead of bottom

## [0.7.2] - 2025-10-08

### Added

- feat(ux): User messages for quick analysis button clicks (shows "Start X analysis for symbol...")
- feat(ux): Table-based analysis formatting for better readability
- feat(ux): Removed redundant explanatory text from analysis outputs

## [0.7.1] - 2025-10-08

### Added

- feat(ux): Auto-scroll to chat messages when new messages arrive
- feat(ux): BLUF-formatted analysis output (Bottom Line Up Front principle)

## [0.7.0] - 2025-10-08

## [0.6.1] - 2025-10-08

### Added

- fix: Update nginx to listen on port 8080 for non-root compatibility

## [0.4.5] - 2025-10-08

### Added

- Add chat delete UI with optimistic updates and confirmation dialog

## [0.4.1] - 2025-10-07

### Fixed

- **API URL Fallback to Localhost** (Critical)
  - Fixed `VITE_API_URL` fallback logic treating empty string as falsy
  - Bug: `const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000"`
  - Empty string is falsy in JavaScript, so fallback to localhost:8000 was triggered
  - Browser tried to connect to user's local machine instead of relative API URLs
  - Changed fallback to empty string for proper relative URL behavior
  - File: `frontend/src/services/authService.ts`

### Architecture

- **Clarified Pod Architecture**
  - Frontend and backend run in **separate pods** (not same pod)
  - Frontend pod serves static files via nginx
  - React JavaScript runs in **user's browser**, not in pod
  - Ingress routes: `/api/*` → backend pod, `/*` → frontend pod
  - Browser needs relative URLs to reach backend via ingress

## [0.4.0] - 2025-10-07

### Planned

- Advanced charting with TradingView integration
- Chat history persistence
- Mobile responsive design improvements

---

## [0.1.0] - 2025-10-04

**Initial Release** - Walking Skeleton Complete

### Added

- **Core UI Components**
  - Chat interface for conversational analysis
  - Message input with analysis parsing
  - Response display with formatted results
  - Loading states and error handling

- **Market Data Features**
  - Stock symbol search with autocomplete
  - Interval selection (1d/1h/5m)
  - Period selection (1mo/3mo/6mo/1y/2y)
  - Price chart visualization (placeholder)

- **Analysis Integration**
  - Fibonacci retracement analysis display
  - Fundamental analysis cards
  - Stochastic oscillator visualization
  - React Query for API state management

- **Infrastructure**
  - React 18 with TypeScript 5
  - Vite build system
  - TailwindCSS styling
  - Nginx production server
  - Docker multi-stage builds

- **API Client**
  - Axios-based API client with error handling
  - Environment-aware baseURL configuration
  - Request/response type definitions
  - Health check integration

### Fixed

- **Frontend BaseURL Hardcoded** (Critical Bug)
  - Smart baseURL detection for production vs development
  - Use relative URLs in production for nginx proxy
  - Prevents CORS errors in deployed environment

### Changed

- **Message Parsing**
  - Extract symbol from user messages
  - Parse interval and period preferences
  - Default to sensible values (1d, 3mo)

### Infrastructure

- **Deployment**
  - Local Docker Compose
  - Nginx reverse proxy for API calls
  - Production-optimized builds

- **Development**
  - Hot module replacement (HMR)
  - ESLint and Prettier configuration
  - TypeScript strict mode

### Dependencies

- React 18.3.1
- TypeScript 5.7.3
- Vite 6.0.7
- TailwindCSS 3.4.17
- React Query (TanStack Query) 5.64.2
- Axios 1.7.9

### Breaking Changes

None - Initial release

### Known Issues

- No chart visualization (placeholder only)
- No conversation history persistence
- Mobile UI needs optimization

---

## Version History

- **v0.1.0** (2025-10-04): Initial release - Walking skeleton complete
- **v0.2.0+**: Conversational chat with persistence, advanced charting,
  portfolio dashboard, i18n with write-time translation.
