# ProjectPilot

**An autonomous, multi-agent mentor for academic projects.** ProjectPilot helps a student team refine its
project scope, find datasets and prior work, plan milestones against the real deadline, and review submitted
progress against a checklist that faculty can customise. A scheduler checks in on every project by itself and
flags teams that are falling behind.

> Academic project, Neural Networks & Deep Learning (P29: Agentic AI Applications - Autonomous Academic
> Project Mentor). Satvik Pathak (CO23358) and Shivam Vats (CO23361).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design.

## Run locally

```bash
cp .env.example .env          # add ANTHROPIC_API_KEY
docker compose up --build     # API on http://localhost:8000
```

Tests: `docker compose run --rm api pytest -q`

## Credits

- Landing animation inspired by Rinkit Adhana's [landing-page animation](https://www.linkedin.com/posts/rinkitadhana_worked-on-this-landing-page-animation-activity-7537563024732151808-XBEr). The
  particle engine in `frontend/src/features/particles/` is our own WebGL2 implementation.
- The direction-aware cube cards in the How it works section follow Noel Delgado's "Direction Aware 3D Cube Animation"
  technique (CodePen, MIT), written from scratch for React in `frontend/src/components/landing/sections/cube-card.tsx`.
- The screenshot ring in the See it work section follows the GSAP 3D carousel pattern (drag with inertia,
  snapping to a panel), built on [GSAP](https://gsap.com) with Draggable and InertiaPlugin, installed from npm under the GSAP
  standard licence and bundled with the app (no CDN). The screenshots are our own, taken from the app on demo data.
- Wordmark type: [Unbounded](https://github.com/googlefonts/unbounded) ExtraBold by The Unbounded Project Authors, SIL Open Font License 1.1, self-hosted
  from `frontend/src/fonts/` as a Latin subset of the 800 instance (licence text in `frontend/src/fonts/OFL-Unbounded.txt`).
- Interface and heading type: [Funnel Display](https://github.com/Dicotype/Funnel) by Dicotype (NORD ID, Kristian Möller),
  SIL Open Font License 1.1, self-hosted from `frontend/src/fonts/` (licence text in `frontend/src/fonts/OFL-FunnelDisplay.txt`).
