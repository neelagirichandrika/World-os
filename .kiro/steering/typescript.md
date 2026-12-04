---
inclusion: fileMatch
fileMatchPattern: "apps/web/**/*.{ts,tsx}"
---

# TypeScript / web rules

- `strict` TypeScript, no `any` (use `unknown` and narrow). `npm run typecheck` and `npm run format:check` must pass.
- API types come from `src/api/generated/` (run `npm run gen:types`). Never hand-write a type that exists in `packages/contracts`. Do not edit generated files.
- All HTTP goes through one typed client in `src/api/`. Components do not call `fetch` directly.
- Three.js: dispose geometries, materials, textures and renderers on unmount. Scene logic lives in `src/scene/`, React UI in `src/ui/`. Keep render loops out of React state.
- Coordinates match the contracts (Y-up, meters). Do no unit conversion in the web app.
- Server state: TanStack Query. UI state: Zustand. No spatial computation in the browser except picking and visual helpers; answers come from the API.
- Treat asset URLs as untrusted: load only signed URLs returned by the API; block other URI resolution in loaders.
- Accessibility: keyboard reachable controls, visible focus, labels on icon buttons.
