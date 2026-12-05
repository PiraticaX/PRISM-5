# UI Design System — Tactical Monochrome V2.0

The frontend implements the Tactical Monochrome V2.0 system specified in the Product Engineering
Handbook. All values below are the ones in `frontend/src/styles/tokens.css` and `app.css`.

## Brand

* Logo files are used **exactly as supplied** from `assets/brand/` (served at `/brand/…`): the round
  mark `qiris-mark.png` in the top bar and the lockup `qiris-lockup.jpg` on the startup and sign-in
  screens. They are displayed with `object-fit: contain` (never stretched, cropped, recoloured or
  redrawn) and never used as a watermark. Startup check PF-10 verifies the files against
  `assets/brand/SHA256SUMS`.
* Product name: **PRISM-LAB**; subtitle: *Electronic Co-Pilot | Simulation, Engineering & Assurance Platform*.

## Palette

| Token | Hex | Role | Share |
|---|---|---|---|
| `--carbon-black` | #101310 | application background | ~65 % |
| `--armour-graphite` | #1B211E | panels, surfaces | ~20 % |
| `--gunmetal` | #303833 | dividers, structure | ~7 % |
| `--military-olive` | #78866B | brand accent, selection, focus | ~3 % |
| `--instrument-white` | #E1E6DC | primary text, instrument symbology | |
| `--muted-titanium` | #929C94 | metadata, secondary text | |
| `--nominal-green` | #79B98A | verified nominal only | |
| `--caution-amber` | #D9AD54 | degraded, review required | |
| `--critical-red` | #D95151 | confirmed critical, missing, invalid | |

Contrast (WCAG 2.1, measured by the VV-025 E2E test): instrument white on carbon black ≥ 7:1;
muted titanium on both surfaces ≥ 4.5:1. A high-contrast preference (Settings) raises secondary
text to instrument white.

Status colours are **reserved**: green, amber and red are never used for decoration or as chart
series colours.

## Typography

| Token | Family | Use |
|---|---|---|
| `--font-sans` | IBM Plex Sans | body, forms |
| `--font-mono` | IBM Plex Mono | values, identifiers, hashes, clocks |
| `--font-din` | Barlow Semi Condensed (substitute for DIN 1451; see Known Limitations) | headings, instrument labels |

Fonts are bundled through `@fontsource` packages, so no font is fetched from the internet.

## Status language — never colour alone

Every status is rendered by the `Tag` component as **colour + shape glyph + text**:

| Glyph | Meaning examples | Class |
|---|---|---|
| ✓ | VALID, PASS, CONFIRMED, MATCH, INTACT | nominal |
| ◐ ◷ ≠ ? ⧉ ⇅ | DEGRADED, STALE, CONFLICTING, UNCALIBRATED, DUPLICATE, OUT_OF_ORDER | caution |
| ∅ ✕ ▲ | MISSING / UNAVAILABLE, INVALID / FAIL / MODIFIED, critical | critical |
| ≈ → T – | ESTIMATED, PREDICTED, THEORETICAL, NOT_RUN (dashed outline) | neutral dashed |
| S M ƒ | SIMULATED_OBSERVATION, MEASURED, DERIVED | data-type |

Data-type labels (SIMULATED_OBSERVATION, ESTIMATED, PREDICTED, MEASURED, DERIVED, THEORETICAL) are
shown next to values so synthetic, estimated and predicted numbers are never mistaken for measured ones.

## Values

* `Val` shows `UNAVAILABLE` / `MISSING` with the ∅ glyph — a missing value is **never shown as 0**.
* Units are always printed next to values (kt, ft, ft/min, °, kg, kg/h, MPa, V, °C, ms, MB).
* Instruments: an unavailable PFD instrument is replaced by a red cross with the instrument name
  and `UNAVAILABLE`; degraded instruments get a dashed amber box and a validity badge.

## Controls

* Minimum control height 36 px; 2 px radius; visible focus ring in olive.
* `Btn` with a `reason` is disabled and exposes the reason as tooltip and `aria-description`
  (verified by E2E). Destructive actions require a confirmation dialog.
* Every interactive element has an accessible name (verified across all modules by VV-025 E2E).
* Density (comfortable / compact) and high-contrast preferences are stored locally (Settings).

## Charts

Charts follow the dataviz method: one y-axis; thin 2 px lines; recessive grid; a legend whenever
there are two or more series; series identity carried by colour **and** dash pattern; null gaps
break lines instead of interpolating; crosshair tooltip on hover. Categorical series palette
(validated with the dataviz palette validator against #1B211E, all checks pass):
`--series-1 #338ced`, `--series-2 #e76624`, `--series-3 #00a888`, `--series-4 #9887ef`.
Single-series charts use instrument white.

## Motion

No decorative animation, glow, scan-line or "cyberpunk" effects. The only motion is live data
(instrument updates, replay).
