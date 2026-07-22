# Handoff

## State
GENUS attendance system: `main` = full system (152 tests, deployed-ready). `dashboard-improvements` (current branch) = 6 UX improvements + polish on top of main, **183 tests green**, committed (HEAD 7e0e161). Both pushed. This repo now also tracks CLAUDE.md (project catch-up doc) + this handoff for cross-machine migration. Read CLAUDE.md first.

## Next
1. Final double-review of the integrated `dashboard-improvements` branch (2 independent reviewers over the combined diff main..HEAD), fix anything found, then merge to main. The polish commit (7e0e161) is green but not yet review-gated.
2. Then deploy (owner provides: BotFather token, their Telegram ID, Heroku app + Postgres Mini, venue GPS coords).

## Context
Never auto-resume a user-stopped subagent — always ask (the integrated polish agent was stopped by the user; its work was complete+green and has since been committed at the user's direction). Build style: subagent-driven, TDD, per-task double-review, style rules (descriptive names, no ternaries, no alignment padding), naive Singapore time, single write path, autoescaped templates. Global Claude config + project memory live in private AHerdOfHLMilk/claude-essentials under "Claude memory and preferences/"; restore on the new machine per CLAUDE.md's Migrating section. `.superpowers/` (1842 build files), `.env`, `*.db` intentionally not tracked.
