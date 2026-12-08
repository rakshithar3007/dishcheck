# DishCheck — Restaurant Digital Menu Frontend (`Mr. Biriyaniwala`)

Premium, restaurant-specific digital menu website frontend designed for table QR-code access and multi-restaurant configuration, powered by DishCheck.

**Current Scope:** Frontend only (no backend, database, API calls, RAG, or live AI chatbot). Structured mock data lives in [`js/restaurants.js`](js/restaurants.js).

## Quick start

Serve the folder from any static HTTP server (required for blob-loading hero clips):

```bash
npx serve .
```

## Multi-restaurant switching (Frontend demo)

The frontend resolves the active restaurant configuration from `/r/<slug>` or `?r=<slug>` via `window.resolveRestaurantConfig()` in [`js/restaurants.js`](js/restaurants.js):
- Default: `mr-biriyaniwala` (`?r=mr-biriyaniwala`)
- Alternate demo config: `green-leaf-kitchen` (`?r=green-leaf-kitchen`)

Each restaurant config controls branding, theme colors, typography, hero signature clips, menu categories, dishes, ingredients, sample allergen notices, sample reviews, hours, and contact info.

## Swapping in your own Google Flow renders

1. Generate your stills and films using [`docs/ASSET-PROMPTS.md`](docs/ASSET-PROMPTS.md).
2. Drop raw downloads into `assets/` and run [`scripts/process.sh`](scripts/process.sh) with `ffmpeg` installed.
