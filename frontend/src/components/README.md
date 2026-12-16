# frontend/src/components - React components

One folder per feature. Pages in `src/app/` import from here.

| Folder | What | Used by |
|---|---|---|
| `ui/` | Base primitives (button, card, dialog, select, tabs, table, tooltip, ...) in the shadcn/ui style: Radix UI + `class-variance-authority` + `cn()` from `@/lib/utils`. Restyle here, not in pages. | everywhere |
| `project/` | `new-project-dialog.tsx`, `project-tabs.tsx`, `use-project-id.ts` | project pages, dashboard |
| `mentor/` | `composer.tsx`: the chat input | `projects/[id]/mentor` |
| `scope/` | scope editor, document, version history, compare and diff, `scope-proposal-review.tsx` | `projects/[id]/scope` |
| `datasets/` | `dataset-card.tsx`, `paper-list.tsx` | `projects/[id]/datasets` |
| `plan/` | `gantt.tsx`, `milestone-list.tsx`, `plan-proposal-review.tsx` | `projects/[id]/plan` |
| `reviews/` | `submit-form.tsx` (upload), `score-trend.tsx`, `review-bits.tsx` | `projects/[id]/reviews` |
| `trace/` | live agent trace: `trace.tsx`, `run-drawer.tsx`, `proposal-card.tsx`, `usage-meter.tsx`, `use-run-agent.tsx` | every page that runs an agent, `runs/[id]` |
| `ml/` | `novelty-card.tsx`, `score-breakdown.tsx`, `prior-chip.tsx`, `similar-projects-panel.tsx` | scope, reviews, faculty, dataset cards |
| `trained/` | `predicted-labels.tsx`, `models-section.tsx` (our trained models) | scope, datasets, evals |
| `faculty/` | `health-chart.tsx` | `faculty` |
| `landing/` | public landing page (`landing-hero.tsx`, `sections/`) | `src/app/page.tsx` |

Top-level files are app-wide: `app-shell.tsx` (layout and nav), `providers.tsx` (theme, React Query, auth, tooltips),
`require-auth.tsx`, `markdown.tsx`, `states.tsx` (`EmptyState`, `ErrorState`, `PageHeader`), `waking-banner.tsx`,
`simulated-banner.tsx`, `agent-badge.tsx`, `score-ring.tsx`, `health.tsx`, `theme-toggle.tsx`, `site-nav.tsx`, `logo.tsx`.

Components never call `fetch` themselves: they use `@/lib/api` and the hooks in `@/lib/queries`, `@/lib/ml`, `@/lib/trained`.
