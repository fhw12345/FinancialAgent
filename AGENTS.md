# FinancialAgent Engineering & Verification Rules

> Auto-loaded workspace rules for all AI coding agents working in `FinancialAgent`.
> Distilled from real regression reviews so fixes never re-break sibling paths.

## 1. Core Verification Mindset (Never Ship a Single-Path Patch)
- **Reproduce first, fix second**: Before editing code for a bug, write or run a failing test/repro that proves the bug exists.
- **Test the full state-machine matrix, not just the reported happy path**: Whenever a fix touches stateful logic, test every entry topology and reverse operation—not just the single sequence mentioned in the bug report.
- **Promote one-off checks into permanent tests**: Never leave regression coverage only in temporary `scratch/` scripts. Every bug fix must add or extend a permanent test in `backend/tests/`, `frontend/src/**/__tests__/`, or `frontend/e2e/`.
- **No heuristic input rewriting or timestamp fabrication**: Never silently mutate explicit user inputs or push event timestamps into the future to fake ordering (`executed_at` / `recorded_at` MUST be authentic UTC timestamps; executed trades MUST reject future dates). Fix contracts explicitly and verify `POST(x)` equals `POST(default) -> PATCH(x)`.
- **No unmigrated dual-track storage or passive drift**: Whenever changing ledger replay or schema, provide an idempotent, reversible reconciler (`holdings_reconciler.py`) that heals pre-upgrade drifted snapshots on startup without requiring fake user writes, and test a real **3-version sequential DB upgrade** with zero post-upgrade writes before first read.
- **Adversarial testing over polite mocks**: Stateful tests MUST inject adversarial conditions—identical timestamps, reversed/permuted UUIDs, minute-truncated UI inputs, and independent step-by-step reference oracles (checking EVERY intermediate state, not just final undo).
- **Real UI modal E2E over API-only checks**: Ledger E2E verification MUST drive the actual browser modals (`Add Holding`, `Edit Holding`, `Add Transaction` consecutive same-minute submissions, explicit backdated time entry, and page reload)—never claim UI verification via `fetch()` alone.

## 2. Mandatory Invariant Matrices by Subsystem

### A. Portfolio Holdings, Transactions & Cost-Basis Ledger
Files: `backend/src/services/holdings_ledger.py`, `backend/src/api/portfolio/holdings.py`, `backend/src/api/portfolio/user_transactions.py`, `backend/src/database/repositories/holding_repository.py`, `frontend/src/components/portfolio/AddTransactionModal.tsx`
- **Reversibility invariant**: For ANY valid state $S$, applying ANY valid transaction $T$ (BUY or SELL) and immediately deleting $T$ MUST restore $S$ to the exact same `quantity`, `avg_price`, and `cost_basis`.
- **Summary consistency invariant**: After any create/edit/delete/refresh, `GET /api/portfolio/summary` total market value and cost basis MUST match the sum of visible rows from `GET /api/portfolio/holdings` (no `-100%` phantom loss or stale `$0` quote mismatch).
- **Required 6-topology test matrix** (see `backend/tests/test_ledger_invariants_and_r3.py`):
  1. Pure-transaction creation (`BUY -> full SELL -> delete SELL` must NOT double shares; explicitly distinguish `0.0` pure-tx baseline from `None` unknown).
  2. Manual opening lot (`POST /holdings -> full SELL -> edit partial -> delete SELL`).
  3. Manual basis edit (`POST /holdings -> PATCH /holdings/{id} -> BUY -> delete BUY` must preserve the `PATCH`ed basis).
  4. Mixed opening lot + multiple BUYs + partial SELL + full liquidation + undo all.
  5. Pure-tx partial SELL -> full liquidation -> re-BUY -> step-by-step undo.
  6. Consecutive transaction modal re-open (`AddTransactionModal`): form must open blank, auto-recompute `qty * price` on type/paste, and preserve manual total override across notes-only edits.

### B. Multi-Tab Chat Streaming, Drafts & Context Isolation
Files: `frontend/src/components/EnhancedChatInterface.tsx`, `frontend/src/components/chat/useChatDrafts.ts`, `frontend/src/components/chat/useChatRunSync.ts`, `backend/src/api/runs.py`, `backend/src/api/chat/streaming/*`
- **Both session lifecycles required**: Always test BOTH **(1) brand-new session (`__new__` -> first backend `chatId` assigned) -> immediate action/jump** AND **(2) reopening an existing chat from sidebar history**.
- **Bidirectional multi-tab rule (NO MOCKS)**: Never use `page.route()` alone to claim cross-tab sync works. Open two real Playwright pages (`context.newPage()`):
  - **Forward**: Tab A starts stream -> Tab A clicks Stop -> Tab B auto-converges without reload.
  - **Reverse**: Tab A starts stream -> Tab B opens same chat & clicks Stop -> Tab A MUST receive cancellation, unlock its composer, and allow immediately starting a New Chat.

### C. Responsive Layout & Charts (390x844 & 1024x768)
Files: `frontend/src/components/chart/useChart.ts`, `frontend/src/components/chart/ChartHeader.tsx`, `frontend/src/components/EnhancedChatInterface.tsx`, `frontend/src/App.tsx`
- **Cold-start viewport rule**: Always launch the browser context ALREADY at `390x844` and `1024x768` (never test only by resizing down from desktop `1440x900`).
- **Real layout assertion**: Checking `scrollWidth <= clientWidth` is necessary but NOT sufficient. For chart drawers, assert that after opening the drawer (without resizing the window), the rendered `<canvas>` has `boundingBox().width > 240`, controls wrap cleanly without clipping, and primary nav items remain visible and clickable.

### D. Upstream Data Filtering, Markdown Rendering & Observability UI
- **Golden real-world fixtures**: For ticker/news/entity filters (e.g., `backend/src/services/formatters/market.py`), always test with real directory names (like `"Seabridge Gold, Inc. Ordinary Shares (Canada)"`) and real colliding headlines (like `"Banco Santander, S.A. Announces Exchange Offer for Preferred Shares"`), not toy strings.
- **Zero raw-markup scan**: E2E checks on rendered chat/report/progress content must assert zero leaked `<details`, `<summary`, `<strong`, or unrendered `**` residue.
- **Honest empty/error/ungraded states**: Loading, unreachable services, 0-token config failures, and ungraded (`judge === null`) evaluations must render `—` with explicit status context—never misleading `0` / `$0.000` / `0.0%`.

## 3. Repository & Live-Stack Hygiene
- **Max 800 lines per source file** (`scripts/check-repository-policy.py --base origin/main`).
- **Never run `docker compose down -v`** and **never leave synthetic test holdings, transactions, or chats** in the live stack (`:3015` / `:18097`); always clean up in `finally` blocks or use an isolated test DB.
- **Before opening a PR**, verify:
  - Backend: `ruff`, `black`, `mypy`, `bandit`, `pytest` (including invariant matrices).
  - Frontend: `eslint --max-warnings 0`, `tsc --noEmit`, `vitest --run`, `vite build`.
  - Real-browser Playwright E2E on the live stack with **0 browser console errors**.
