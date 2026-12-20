#!/usr/bin/env python3
"""WebForge prepare step.

Reads workflow inputs from WF_* environment variables (never argv, so user
input is never interpolated into a shell command), inspects the target site
for its PWA manifest / icons / title / theme color, and generates:

  App/Config.json                     baked-in app configuration
  App/Assets.xcassets/AppIcon.appiconset/icon-1024.png   (1024x1024, no alpha)
  App/Assets.xcassets/LaunchBackground.colorset/Contents.json
  project.yml                         XcodeGen spec

Icon failures never fail the build: a letter icon on the theme color is
generated as a fallback. Stdlib + Pillow only.
"""

import io
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "App"
USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 "
    "Mobile/15E148 Safari/604.1"
)
DEFAULT_THEME = "#111827"


def env_bool(name, default):
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("true", "1", "yes", "on")


def env_choice(name, default, allowed):
    raw = (os.environ.get(name) or "").strip().lower()
    return raw if raw in allowed else default


def fetch(url, limit):
    """GET a URL, return (final_url, bytes) or (url, None) on any failure."""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/json,image/*,*/*;q=0.8",
            "Accept-Encoding": "identity",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.geturl(), response.read(limit)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"warning: fetch failed for {url}: {exc}")
        return url, None


def validate_url(raw):
    url = (raw or "").strip()
    if not url:
        sys.exit("error: url input is empty")
    if any(ch.isspace() or ord(ch) < 0x20 for ch in url):
        sys.exit("error: url contains whitespace or control characters")
    if "://" not in url:
        url = "https://" + url
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        sys.exit(f"error: unsupported URL scheme: {parsed.scheme!r}")
    if not parsed.hostname:
        sys.exit("error: url has no host")
    if parsed.username or parsed.password:
        # Credentials would end up baked into the IPA and printed in logs.
        sys.exit("error: urls with embedded credentials are not supported")
    return url, parsed


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self.theme_color = None
        self.manifest_href = None
        self.icons = []  # (size_px, href)

    def handle_starttag(self, tag, attrs):
        attr = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        elif tag == "meta" and attr.get("name", "").lower() == "theme-color":
            if attr.get("content"):
                self.theme_color = attr["content"].strip()
        elif tag == "link":
            rel = attr.get("rel", "").lower()
            href = attr.get("href", "").strip()
            if not href:
                return
            if "manifest" in rel.split():
                self.manifest_href = href
            elif "apple-touch-icon" in rel or "icon" in rel.split():
                self.icons.append((parse_icon_size(attr.get("sizes", "")), href))

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def parse_icon_size(sizes):
    """'192x192 512x512' -> 512; 'any' -> large; '' -> 0."""
    best = 0
    for token in (sizes or "").lower().split():
        if token == "any":
            best = max(best, 1024)
            continue
        match = re.match(r"(\d+)x(\d+)", token)
        if match:
            best = max(best, int(match.group(1)), int(match.group(2)))
    return best


def normalize_theme(raw):
    if not raw:
        return None
    value = raw.strip().lower()
    match = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", value)
    if not match:
        return None
    digits = match.group(1)
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return "#" + digits


def theme_rgb(theme):
    digits = theme.lstrip("#")
    return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4))


def clean_app_name(raw):
    name = re.sub(r"\s+", " ", (raw or "")).strip()
    name = "".join(ch for ch in name if ord(ch) >= 0x20)
    return name[:40].strip()


def name_from_title(title):
    title = clean_app_name(title)
    if not title:
        return ""
    # "Example Site | Home" / "Example Site - Watch" -> "Example Site"
    parts = re.split(r"\s+[|\-–—:·]\s+", title)
    if parts and len(parts[0]) >= 2:
        return clean_app_name(parts[0])
    return title


def slugify(text, fallback):
    slug = re.sub(r"[^a-z0-9]+", "", (text or "").lower())
    return slug or fallback


def product_name(app_name):
    name = re.sub(r"[^A-Za-z0-9]+", "", app_name)
    if not name:
        name = "WebApp"
    if name[0].isdigit():
        name = "App" + name
    return name[:40]


def download_icon(candidates, theme, app_name):
    """Try each candidate URL; fall back to a generated letter icon."""
    for url in candidates:
        if not url:
            continue
        _, data = fetch(url, 10 * 1024 * 1024)
        if not data:
            continue
        try:
            image = Image.open(io.BytesIO(data))
            if image.format == "ICO":
                # Pillow exposes ICO frames via .size selection.
                try:
                    largest = max(image.ico.sizes())
                    image.size = largest
                except Exception:
                    pass
            image.load()
            return square_icon(image, theme)
        except Exception as exc:
            print(f"warning: could not use icon {url}: {exc}")
    print("warning: no usable site icon; generating letter icon")
    return letter_icon(theme, app_name)


def square_icon(image, theme):
    image = image.convert("RGBA")
    width, height = image.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    image = image.crop((left, top, left + side, top + side))
    image = image.resize((1024, 1024), Image.LANCZOS)
    # App icons must not have an alpha channel: flatten onto theme color.
    background = Image.new("RGB", (1024, 1024), theme_rgb(theme))
    background.paste(image, mask=image.split()[3])
    return background


def letter_icon(theme, app_name):
    rgb = theme_rgb(theme)
    image = Image.new("RGB", (1024, 1024), rgb)
    draw = ImageDraw.Draw(image)
    letter = (app_name.strip()[:1] or "W").upper()
    luminance = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
    fill = (0, 0, 0) if luminance > 153 else (255, 255, 255)
    font = load_font(560)
    draw.text((512, 512), letter, font=font, fill=fill, anchor="mm")
    return image


def load_font(size):
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def write_launch_background(theme):
    r, g, b = (component / 255 for component in theme_rgb(theme))
    contents = {
        "colors": [
            {
                "color": {
                    "color-space": "srgb",
                    "components": {
                        "red": f"{r:.3f}",
                        "green": f"{g:.3f}",
                        "blue": f"{b:.3f}",
                        "alpha": "1.000",
                    },
                },
                "idiom": "universal",
            }
        ],
        "info": {"author": "xcode", "version": 1},
    }
    path = APP_DIR / "Assets.xcassets" / "LaunchBackground.colorset" / "Contents.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(contents, indent=2) + "\n")


def yaml_string(value):
    # JSON double-quoted strings are valid YAML scalars.
    return json.dumps(str(value))


def write_project_yml(app_name, bundle_id, orientation, background_audio, final_url):
    orientations = {
        "auto": ["UIInterfaceOrientationPortrait",
                 "UIInterfaceOrientationLandscapeLeft",
                 "UIInterfaceOrientationLandscapeRight",
                 "UIInterfaceOrientationPortraitUpsideDown"],
        "portrait": ["UIInterfaceOrientationPortrait"],
        "landscape": ["UIInterfaceOrientationLandscapeLeft",
                      "UIInterfaceOrientationLandscapeRight"],
    }[orientation]
    ipad_orientations = [
        "UIInterfaceOrientationPortrait",
        "UIInterfaceOrientationLandscapeLeft",
        "UIInterfaceOrientationLandscapeRight",
        "UIInterfaceOrientationPortraitUpsideDown",
    ]

    lines = [
        "name: WebForge",
        "options:",
        "  bundleIdPrefix: com.webforge",
        "  deploymentTarget:",
        "    iOS: \"15.0\"",
        "targets:",
        "  WebForge:",
        "    type: application",
        "    platform: iOS",
        "    sources:",
        "      - App",
        "    info:",
        "      path: App/Info.plist",
        "      properties:",
        f"        CFBundleDisplayName: {yaml_string(app_name)}",
        "        UILaunchScreen:",
        "          UIColorName: LaunchBackground",
        "        UISupportedInterfaceOrientations:",
    ]
    lines += [f"          - {item}" for item in orientations]
    lines.append("        UISupportedInterfaceOrientations~ipad:")
    lines += [f"          - {item}" for item in ipad_orientations]
    lines += [
        "        UIFileSharingEnabled: true",
        "        LSSupportsOpeningDocumentsInPlace: true",
        f"        NSCameraUsageDescription: {yaml_string(app_name + ' may use the camera when the website asks for it.')}",
        f"        NSMicrophoneUsageDescription: {yaml_string(app_name + ' may use the microphone when the website asks for it.')}",
        f"        NSPhotoLibraryUsageDescription: {yaml_string(app_name + ' may access your photos when you upload a file on the website.')}",
        f"        NSFaceIDUsageDescription: {yaml_string('Unlock ' + app_name + ' with Face ID.')}",
    ]
    if background_audio:
        lines += [
            "        UIBackgroundModes:",
            "          - audio",
        ]
    if urllib.parse.urlparse(final_url).scheme == "http":
        lines += [
            "        NSAppTransportSecurity:",
            "          NSAllowsArbitraryLoads: true",
        ]
    lines += [
        "    settings:",
        "      base:",
        f"        PRODUCT_NAME: {yaml_string(product_name(app_name))}",
        f"        PRODUCT_BUNDLE_IDENTIFIER: {yaml_string(bundle_id)}",
        "        MARKETING_VERSION: \"1.0\"",
        "        CURRENT_PROJECT_VERSION: \"1\"",
        "        TARGETED_DEVICE_FAMILY: \"1,2\"",
        "        ASSETCATALOG_COMPILER_APPICON_NAME: AppIcon",
        "        SWIFT_VERSION: \"5.0\"",
        "        IPHONEOS_DEPLOYMENT_TARGET: \"15.0\"",
        "schemes:",
        "  WebForge:",
        "    build:",
        "      targets:",
        "        WebForge: all",
        "    run:",
        "      config: Release",
        "",
    ]
    (ROOT / "project.yml").write_text("\n".join(lines))


def main():
    url, parsed = validate_url(os.environ.get("WF_URL", ""))
    user_name = clean_app_name(os.environ.get("WF_APP_NAME", ""))
    user_icon = (os.environ.get("WF_ICON_URL", "") or "").strip()
    if user_icon and "://" not in user_icon:
        user_icon = "https://" + user_icon

    background_audio = env_bool("WF_BACKGROUND_AUDIO", True)
    orientation = env_choice(
        "WF_ORIENTATION", "auto", ("auto", "portrait", "landscape"))
    external_links = env_choice(
        "WF_EXTERNAL_LINKS", "safari", ("safari", "in_app", "block"))

    # --- Inspect the site (all best-effort; failures degrade gracefully) ---
    page_url, html = fetch(url, 2 * 1024 * 1024)
    parser = PageParser()
    if html:
        try:
            parser.feed(html.decode("utf-8", errors="replace"))
        except Exception as exc:
            print(f"warning: HTML parse failed: {exc}")

    manifest = {}
    manifest_url = None
    if parser.manifest_href:
        manifest_url = urllib.parse.urljoin(page_url, parser.manifest_href)
        _, raw = fetch(manifest_url, 1024 * 1024)
        if raw:
            try:
                manifest = json.loads(raw.decode("utf-8", errors="replace"))
            except (ValueError, UnicodeDecodeError) as exc:
                print(f"warning: manifest parse failed: {exc}")

    # --- Final start URL ---
    final_url = url
    user_path_is_root = parsed.path in ("", "/") and not parsed.query
    start_url = manifest.get("start_url")
    if start_url and user_path_is_root and manifest_url:
        resolved = urllib.parse.urljoin(manifest_url, start_url)
        resolved_parsed = urllib.parse.urlparse(resolved)
        # Only trust start_url on the same host the user asked for.
        if (resolved_parsed.scheme in ("http", "https")
                and resolved_parsed.hostname == parsed.hostname):
            final_url = resolved

    # --- App name ---
    app_name = (
        user_name
        or clean_app_name(manifest.get("short_name", ""))
        or clean_app_name(manifest.get("name", ""))
        or name_from_title(parser.title)
        or clean_app_name((parsed.hostname or "WebApp").removeprefix("www.").split(".")[0].title())
        or "WebApp"
    )

    # --- Theme color ---
    theme = (
        normalize_theme(manifest.get("theme_color"))
        or normalize_theme(parser.theme_color)
        or DEFAULT_THEME
    )

    # --- Icon candidates, best first ---
    candidates = []
    if user_icon:
        candidates.append(user_icon)
    manifest_icons = []
    for icon in manifest.get("icons", []) or []:
        if not isinstance(icon, dict) or not icon.get("src"):
            continue
        purpose = (icon.get("purpose") or "any").lower()
        size = parse_icon_size(icon.get("sizes", ""))
        # Prefer plain "any" icons; maskable ones have built-in padding.
        rank = size + (100000 if "any" in purpose.split() else 0)
        manifest_icons.append(
            (rank, urllib.parse.urljoin(manifest_url or page_url, icon["src"])))
    candidates += [href for _, href in sorted(manifest_icons, reverse=True)]
    page_icons = sorted(parser.icons, reverse=True)
    candidates += [urllib.parse.urljoin(page_url, href) for _, href in page_icons]
    candidates.append(urllib.parse.urljoin(page_url, "/favicon.ico"))

    icon = download_icon(candidates, theme, app_name)
    icon_path = APP_DIR / "Assets.xcassets" / "AppIcon.appiconset" / "icon-1024.png"
    icon_path.parent.mkdir(parents=True, exist_ok=True)
    icon.save(icon_path, format="PNG")

    # --- Config.json ---
    config = {
        "url": final_url,
        "appName": app_name,
        "themeColor": theme,
        "backgroundAudio": background_audio,
        "pictureInPicture": env_bool("WF_PICTURE_IN_PICTURE", True),
        "popupBlocker": env_bool("WF_POPUP_BLOCKER", True),
        "downloads": env_bool("WF_DOWNLOADS", True),
        "floatingControls": env_bool("WF_FLOATING_CONTROLS", True),
        "keepAwake": env_bool("WF_KEEP_AWAKE", False),
        "privateMode": env_bool("WF_PRIVATE_MODE", False),
        "appLock": env_bool("WF_APP_LOCK", False),
        "desktopMode": env_bool("WF_DESKTOP_MODE", False),
        "hideStatusBar": env_bool("WF_HIDE_STATUS_BAR", False),
        "respectSafeArea": env_bool("WF_RESPECT_SAFE_AREA", True),
        "orientation": orientation,
        "externalLinks": external_links,
    }
    (APP_DIR / "Config.json").write_text(json.dumps(config, indent=2) + "\n")

    # --- Bundle ID / project ---
    host_slug = slugify((parsed.hostname or "").removeprefix("www."), "webapp")
    if host_slug[0].isdigit():
        host_slug = "app" + host_slug
    bundle_id = f"com.webforge.{host_slug}"
    write_launch_background(theme)
    write_project_yml(app_name, bundle_id, orientation, background_audio, final_url)

    ipa_name = f"{slugify(app_name, 'webapp')}.ipa"
    print(f"app name:   {app_name}")
    print(f"start URL:  {final_url}")
    print(f"bundle ID:  {bundle_id}")
    print(f"theme:      {theme}")
    print(f"IPA name:   {ipa_name}")

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write(f"app_name={app_name}\n")
            handle.write(f"bundle_id={bundle_id}\n")
            handle.write(f"ipa_name={ipa_name}\n")
            handle.write(f"product_name={product_name(app_name)}\n")


if __name__ == "__main__":
    main()
