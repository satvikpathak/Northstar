# ProjectPilot

**An autonomous, multi-agent mentor for academic projects.** ProjectPilot helps a student team refine its
project scope, find datasets and prior work, plan milestones against the real deadline, and review submitted
progress against a checklist that faculty can customise. A scheduler checks in on every project by itself and
flags teams that are falling behind.

> Final-year project, Neural Networks & Deep Learning (P29: Agentic AI Applications - Autonomous Academic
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
- Display type: [Figtree](https://github.com/erikdkennedy/figtree) Black by Erik Kennedy, SIL Open Font License 1.1, self-hosted
  from `frontend/src/fonts/` (licence text in `frontend/src/fonts/OFL.txt`).
- Interface and heading type: [Funnel Display](https://github.com/Dicotype/Funnel) by Dicotype (NORD ID, Kristian Möller),
  SIL Open Font License 1.1, self-hosted from `frontend/src/fonts/` (licence text in `frontend/src/fonts/OFL-FunnelDisplay.txt`).
- Cube cards adapted from Noel Delgado's direction-aware hover CodePen.
