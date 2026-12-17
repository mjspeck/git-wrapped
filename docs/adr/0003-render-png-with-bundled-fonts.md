# Render a PNG with Pillow and bundled fonts

**Status:** Proposed, 2026-12-17

## Context

GitHub shows README images through its image proxy. An SVG there cannot load web fonts and falls back to whatever fonts the viewer has, so the layout shifts between machines. The card relies on a display font for the year and a monospace font for labels.

## Decision

The script draws the card with Pillow at twice the 1200 × 630 layout size and saves a PNG. It bundles Archivo Black, JetBrains Mono, and Space Grotesk under the SIL Open Font License in `fonts/`. By default, colours derive from one accent: a preset theme name or any `#RRGGBB` value. Every component also has a named colour key that the user can override.

## Alternatives

- SVG with system fonts: renders differently per viewer.
- SVG with base64-embedded fonts: works in most browsers, but the file grows by the font size and some viewers ignore embedded fonts.
- A headless browser rendering HTML: heavy to install in every workflow run.

## Consequences

The card looks the same everywhere and needs only Pillow. A PNG does not scale as cleanly as SVG and cannot follow the viewer's light or dark mode, so the card is always dark. Each layout change means editing pixel coordinates in Python.
