# Financial Agent - 个人本地工具

> This is a personal single-user local fork. Cloud deployment, multi-user auth,
> and credit billing have been removed. Run via `docker compose up`, hit
> `localhost:3000`.

## Tech Stack

| Layer    | Technology                                       |
| -------- | ------------------------------------------------ |
| Backend  | Python 3.12 + FastAPI + MongoDB + Redis          |
| Frontend | React 18 + TypeScript 5 + Vite + TailwindCSS     |
| AI / LLM | LangChain + LangGraph + unified multi-vendor LLM control plane (Claude / Gemini / OpenAI / GHC / Custom) |
| Runtime  | Docker Compose (local only)                      |

## Local Development

```bash
make dev               # docker compose up (backend, frontend, mongo, redis)
make test              # run all tests
make fmt && make lint  # format + lint
docker compose logs -f backend
curl http://localhost:8000/api/health
```

Frontend commands run inside the container:
`docker compose exec frontend npm <cmd>`

Never run `npm ci` inside Docker containers or Docker image builds. Reuse the
existing frontend image and dependency volume for validation.

After changing any `.env*` file:
`docker compose up -d --force-recreate <service>` — `restart` does NOT reload env vars.

## Code Standards

- Python: Black + Ruff + mypy
- TypeScript: Prettier + ESLint (security + perf plugins)
- File length: max 500 lines per source file
- Pre-commit hook enforces version bump on every commit
- See `docs/development/coding-standards.md`

## Security Rules

NEVER commit secrets (API keys, tokens, passwords, connection strings).

- Use `backend/.env.development` (gitignored) for local secrets
- Placeholders in committed files: `YOUR_KEY_HERE`, `<REDACTED>`
- Run `git diff --staged` before committing and scan for keys

## Before Committing

- [ ] Test locally — verify the change works in the browser / terminal
- [ ] `make fmt && make test && make lint`
- [ ] Bump version: `./scripts/bump-version.sh [backend|frontend] [patch|minor|major]`
- [ ] Update `docs/project/versions/[component]/CHANGELOG.md`
- [ ] No secrets staged

## Development Principles

- Find the root cause; don't patch symptoms
- Start with the simplest fix that works
- Avoid duplicating logic across files
- Compare environments when something works locally but not elsewhere

## Feature Development Workflow

Feature work is complete only after the full repository workflow:

1. Investigate the current implementation and identify the root cause or
   architectural boundary.
2. Write or update `docs/features/<feature>.md` with scope, contracts, risks,
   tests, Playwright scenarios, and acceptance criteria.
3. Implement the smallest complete change while preserving existing behavior
   and code style.
4. Run targeted tests first, then the full backend/frontend quality gates.
5. Run a real browser Playwright scenario and save curated screenshots under
   `docs/features/assets/<task-id>/`.
6. Perform a final code review and fix lifecycle, race, persistence, security,
   and compatibility findings.
7. Bump component versions and update changelogs, roadmap status, feature docs,
   documentation indexes, and a bilingual case study.
8. Stage changes, run `git diff --cached`, scan for secrets, commit the
   implementation, then record its hash in the shipped documentation commit.
9. Push both commits and confirm the branch is synchronized with `origin`.

This workflow is mandatory. Do not mark a feature `shipped`, update its roadmap
status to shipped, or report it complete until the required Playwright E2E has
passed and its curated screenshot evidence is committed.

## Documentation Rules

- 所有 `docs/features/*.md` 必须使用统一 YAML frontmatter（`status` / `version` / `last_updated` / `owner` / `related_paths`）
- `status` 字段枚举：`draft` | `planning` | `in-progress` | `shipped` | `superseded`
- 日期一律 ISO 格式 `YYYY-MM-DD`
- 内部链接全部相对路径；新增 doc 时必须更新 `docs/README.md`
- 添加 / 修改 feature 时同步 `docs/features/<name>.md` 的 `last_updated` 与 `version`
- 修 bug / 踩坑后写一篇 `docs/case-studies/YYYY-MM-DD-<slug>.md`
- 完整规则见 [`docs/development/documentation.md`](docs/development/documentation.md)
