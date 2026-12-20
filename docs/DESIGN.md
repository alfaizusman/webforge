# WebForge — Design (locked 2026-12-20; built and device-tested same day)

## One-liner
Fork the repo → run workflow → enter a website → get an unsigned IPA that opens
that site fullscreen like a real app. No Mac needed. PWA-style, but a real IPA
for sideloading (AltStore/SideStore).

Name **WebForge** chosen by Alfaiz on 2026-12-20 (NXForge + WebForge series).
Private prototype: alfaizusman/webforge-private. Public showcase: alfaizusman/webforge.

## Core design rules
1. Smart defaults: lazy user pastes a URL and hits Run.
2. Core behavior is not optional: swipe back/forward, pull-to-refresh, saved
   cookies/logins, same-site links in-app, login pages in-app.
3. One site = one app. No tabs/multi-site (that's a browser).
4. URL/name/icon baked in at build time; rebuild to change.
5. Public repo = showcase/template; builds in a private copy so the user's
   URL and IPA download link aren't public (same rule as NXForge).
6. Public README stays clean and general ("turn any website into an app");
   never advertise specific uses. Preset recipes cover use cases neutrally.

## Workflow inputs (checklist — LOCKED)
Basics:
- `url` (string, required)
- `app_name` (string, optional — auto from site/PWA manifest)
- `icon_url` (string, optional — auto from manifest/apple-touch-icon/favicon;
  fallback: generated letter icon so the build never dies on icon failure)
- `upload_host` (choice: gofile / dropdrive / both)

Checkboxes (default ON):
- background audio (music keeps playing when locked)
- picture-in-picture
- popup blocker (same-site popups in-app, junk blocked/Safari)
- downloads to Files
- floating back/refresh buttons (fade out)

Checkboxes (default OFF):
- keep screen awake
- private mode (nothing saved after closing — label must warn: no staying
  logged in)
- Face ID app lock
- desktop mode (desktop user-agent)
- hide status bar (immersive)
- respect safe area / notch fix (default ON, added after device testing)

Dropdowns:
- orientation: auto / portrait / landscape
- external links: open in Safari / stay in app / block

~15 inputs, under GitHub's workflow_dispatch limit.

## App behavior
- Fullscreen WKWebView, edge-to-edge, no address bar.
- Status bar + splash match site theme color (from PWA manifest if present).
- Auto-rotate (unless orientation locked), pinch zoom per site viewport.
- Persistent website data store (cookies/localStorage) unless private mode.
- Clear-data option in-app (especially with private/app-lock builds).

## Honest limits (README)
- Not a true PWA: no web push; service-worker/offline support limited in
  WKWebView.
- Google login and DRM video may block embedded webviews.
- Spotify/YouTube may restrict background playback; lock-screen controls basic.
- App Store would reject a plain wrapper — this is for sideloading.

## Reuse from NXForge
Private-fork build pattern, pip cache, concurrency, bug-report template,
GoFile/DropDrive upload, job-summary download link.

## README preset recipes (planned)
- Streaming setup / Music setup / Private setup / Dashboard setup —
  each a table of which boxes to tick.

## Test plan before public
On Alfaiz's iPhone 15: site with PWA manifest, site without, login site,
video site. Test defaults first, then each toggle individually.

## Decided
- Name: WebForge (2026-12-20)
- Minimum iOS: 15+ — widest coverage without losing features (Alfaiz:
  "whichever is best for most people")

## Still to decide
- Repo name availability on GitHub
- Bundle ID scheme (auto-generated, e.g. com.webforge.<slug>)
- Version numbering for generated apps
