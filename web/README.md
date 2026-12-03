# Sundew site

The static site for the Sundew benchmark: the results table, run replays and the case study. Next.js with
`output: "export"`, so there is no server and no runtime API call.

## Build

```bash
pnpm install
pnpm test                 # unit tests (node --test)
pnpm exec next typegen    # once on a fresh clone: writes next-env.d.ts and route types
pnpm typecheck            # tsc --noEmit
pnpm build                # writes the static site to out/
pnpm dev                  # local preview
```

## Data

- **Results** are read from `RESULTS_DIR`, default `../results`.
- **`SITE_URL`** (for example `https://sundew.example`) makes the link-preview image URL absolute. On Vercel it
  defaults to the project's production URL; on other hosts set it when building, or the preview points at
  `http://localhost:3000`.
- **Screenshots** for the replays go in `public/shots/`. `sundew bench export --shots` writes them there, as lossless WebP named
  by content, so a frame repeated across steps or runs is stored once.

## Hosting

Run links are extensionless (`/runs/<id>`), and the export writes `runs/<id>.html`. The host must serve one for the
other. Vercel's Next.js preset does. A plain static upload needs clean URLs turned on.
