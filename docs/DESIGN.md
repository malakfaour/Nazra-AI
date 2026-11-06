# UI design (Figma)

Figma file: https://www.figma.com/design/2K7nX6LLX3h6tGWJUwsyQc  (owner: Malak; share with Nour and Rana via Figma "Share")

**Page "Mobile App"** (Nour, Flutter) - 7 screens: Ready, Listening, Thinking, Answer (EN), Not sure, Answer (Arabic, RTL), Settings.
**Page "Dashboard"** (Nour + Rana, web) - live stream, assistant status (from `WS /events`), frame timeline, Q&A history (`GET /qa-history`).

## Design rules for blind / low-vision users
- One giant hold-to-ask button (240 px). All touch targets at least 64 px tall.
- Big text, high contrast (white / yellow on dark navy). Never rely on colour alone.
- Every state is also spoken (flutter_tts) and has a TalkBack label. Haptic feedback on press and release.
- Arabic uses mirrored (RTL) layout. Test Arabic TTS on a real phone on day one.
- Safety: the UI never says "safe"; "Not sure" screen shown when confidence is low.

## App name
**Nazra** (Arabic: نظرة, "a look / a glance"). Tagline idea: "Your eyes, out loud." Easy to say in English, Arabic and French.
Nazra is also the project name. The GitHub repo is [malakfaour/Nazra-AI](https://github.com/malakfaour/Nazra-AI) (renamed from `world-describer`; the old URL redirects).

## Colour palette v2 (indigo + warm orange) - replaces the navy + yellow palette
Figma variables, collection "Colors". Same names, new values:
| name | hex | use |
|---|---|---|
| bg | `#0F0D2E` | screen background |
| surface | `#1A1745` | cards |
| surface-2 | `#27235E` | inputs, chips, secondary buttons |
| border | `#3B3689` | outlines |
| text | `#F7F5FF` | main text |
| text-muted | `#BDB8E8` | secondary text |
| primary | `#FF9F43` | main buttons, ask button (gradient `#FFC27A` to `#FF8A2B`, soft orange glow) |
| on-primary | `#18123A` | text on primary |
| accent | `#4ADE9A` | success / connected / progress done |
| danger | `#FF5C7A` | live badge, low confidence |
| info | `#7DB8FF` | evidence, objects |
Pulse rings on the Listening screen: `#FF9F43` at 10% and 22% opacity.
Fonts unchanged: Inter (Latin), Noto Sans Arabic (Arabic).

## Known tweaks not yet applied
- Dashboard: first timeline card text ("Pharmacy - open 9 to 5") wraps and makes that card taller; shorten the sample text.
- Mobile "Listening": "RELEASE TO SEND" label is tight inside the button; reduce to 20 px.
- Figma still shows the OLD palette and the old name "World Describer" (the Figma tool limit was reached); apply palette v2 and the name Nazra above.
- Dashboard values (GPU 4.6 / 6.0 GB, sample answers) are placeholders.
