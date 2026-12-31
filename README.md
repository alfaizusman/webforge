# WebForge

Turn any website into a sideloadable iOS app — no Mac needed.

WebForge is a GitHub Actions builder: you enter a website URL, tick the
features you want, and it produces an unsigned IPA that opens that site
fullscreen, like a real app. App name, icon, and theme color are pulled from
the site automatically (PWA manifest first), and you can override them.

One website = one app. If you want three sites, build three IPAs.

## Features

- **Checklist builder** — every feature is a checkbox/dropdown in the
  Run-workflow dialog, with smart defaults. Paste a URL and hit Run, or
  tune it exactly how you like.
- **Auto name, icon, and theme** from the site's PWA manifest (with a
  generated letter icon as fallback, so builds never die on a missing icon).
- **Floating controls** — back / forward / reload / PiP / menu, collapsing
  to one small button so they never block the page.
- **Picture-in-picture** via the floating PiP button, **background audio**,
  **popup blocker**, **downloads to Files**, **keep screen awake**.
- **Private mode** (nothing saved) and **Face ID app lock** for discreet apps.
- **Notch fix on by default** — the site stays below the notch / Dynamic
  Island; untick it for true fullscreen.
- **GoFile or DropDrive upload** (guest or your account), plus a workflow
  artifact fallback.

## ⚠️ Build in a private copy only

> Do not run builds in a public repository: the website URL you enter and
> the IPA download link are visible in the run logs and job summary to
> anyone who can see the repo.
>
> Use **Use this template** to make a **private** copy of this repo, and run
> the workflow there. This repo is the showcase/template only.

## How to build

1. Click **Use this template → Create a new repository**, set it to
   **Private**.
2. (Optional) Add repository secrets if you want uploads tied to your
   accounts: `GOFILE_TOKEN` and/or `DROPDRIVE_TOKEN`. Guest upload works
   without them.
3. Go to **Actions → WebForge Build → Run workflow**.
4. Enter the website URL, adjust the checklist if you like, and run.
5. When it finishes, the download link is in the job summary. The IPA is
   also saved as a workflow artifact for 7 days as a fallback.
6. Sideload the IPA with [AltStore](https://altstore.io) or
   [SideStore](https://sidestore.io). The IPA is **unsigned** — your
   sideloading tool signs it with your Apple ID during install.

Requires iOS 15 or later.

## Inputs

Only the URL is required. Everything else has a smart default, so a lazy
build is: paste URL → Run.

| Input | Default | What it does |
| --- | --- | --- |
| `url` | — (required) | Website to wrap. `https://` is added if you leave it off. |
| `app_name` | auto | App name. Auto-detected from the site's PWA manifest or title. |
| `icon_url` | auto | App icon. Auto-detected from the manifest / touch icon / favicon; a letter icon is generated if the site has none. |
| `upload_host` | `gofile` | Where the IPA is uploaded: `gofile`, `dropdrive`, or `both`. |
| `background_audio` | on | Audio keeps playing when the phone is locked or you switch apps. |
| `picture_in_picture` | on | Picture-in-picture video via the floating PiP button. |
| `popup_blocker` | on | Block popups that try to leave the site. Same-site popups still work. |
| `downloads` | on | File downloads save to the app's Documents, with a share sheet. |
| `floating_controls` | on | Back / forward / reload / PiP / menu buttons that collapse to a small button. |
| `keep_awake` | off | Screen never sleeps while the app is open. |
| `private_mode` | off | Nothing is saved — no cookies or history. You will **not** stay logged in. |
| `app_lock` | off | Face ID / passcode required to open the app. |
| `desktop_mode` | off | Load the desktop version of the site. |
| `hide_status_bar` | off | Full immersive, no status bar. |
| `respect_safe_area` | on | Notch fix: keep the website below the notch / Dynamic Island. Turn off for fullscreen under the notch. |
| `orientation` | `auto` | `auto`, `portrait`, or `landscape`. |
| `external_links` | `safari` | Links to other websites: open in `safari`, stay `in_app`, or `block`. Login pages always stay in-app so sign-in works. |

Always on (not optional): swipe back/forward, pull-to-refresh, saved
logins (unless private mode), same-site links staying in the app, and a
"clear website data" option in the floating menu.

## Preset recipes

Starting points — tick these, leave the rest at defaults.

**Streaming setup**
`picture_in_picture` on, `popup_blocker` on, `keep_awake` on,
`orientation: landscape` (or auto), `hide_status_bar` on.

**Music setup**
`background_audio` on, `floating_controls` on, `orientation: portrait`.

**Private setup**
`private_mode` on, `app_lock` on, custom `app_name` and `icon_url` if you
want it discreet. Remember: private mode means logging in every time.

**Dashboard / tools setup**
`floating_controls` on, `external_links: in_app`, `desktop_mode` on if the
site's mobile layout is poor, `keep_awake` on for wall-mounted displays.

## Honest limits

- This is a website in a native shell, not a true PWA: no web push
  notifications, and offline/service-worker support is limited.
- Some sites restrict embedded webviews — Google sign-in and DRM-protected
  video may refuse to work. That's the site's policy, not a build failure.
- Background playback depends on the site; some players restrict it, and
  lock-screen controls are basic.
- The result is for sideloading. A plain website wrapper would not pass
  App Store review.
- Changing the URL, name, or icon means rebuilding the IPA — they're baked
  in at build time.

## How it works

The workflow inspects the site (PWA manifest, icons, title, theme color),
generates the app configuration and icon, builds a small SwiftUI + WKWebView
app with Xcode on a macOS 26 Intel runner, packages it as an unsigned IPA, and uploads
it to your chosen host. Design notes live in [docs/DESIGN.md](docs/DESIGN.md).

## Tested

On iPhone 15, sideloaded:

- **Wikipedia** — auto name/icon, floating controls, notch fix.
- **YouTube** (mobile site) — video playback and picture-in-picture via the
  floating PiP button.
- **GoFile and DropDrive** uploads, guest mode, no tokens.

Anything not listed here is implemented but not yet device-tested — bug
reports welcome.

## Also by Alfaiz

[**NXForge**](https://github.com/alfaizusman/nxforge) — build unsigned iOS
IPAs from your own Nintendo Switch dump, no Mac needed. Same idea, games
instead of websites.

## License

MIT — see [LICENSE](LICENSE). Forks welcome; a credit link back to this repo
is appreciated.
