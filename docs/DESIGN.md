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

## Colour tokens (Figma variables, collection "Colors")
bg `#0B1220` - surface `#141E33` - surface-2 `#1E2B47` - border `#33436B` - text `#FFFFFF` - text-muted `#B4BFD6`
primary `#FFD60A` - on-primary `#0B1220` - accent `#2EE6A6` - danger `#FF6B6B` - info `#6CB6FF`
Fonts: Inter (Latin), Noto Sans Arabic (Arabic).

## Known tweaks not yet applied
- Dashboard: first timeline card text ("Pharmacy - open 9 to 5") wraps and makes that card taller; shorten the sample text.
- Mobile "Listening": "RELEASE TO SEND" label is tight inside the button; reduce to 20 px.
- Dashboard values (GPU 4.6 / 6.0 GB, sample answers) are placeholders.
