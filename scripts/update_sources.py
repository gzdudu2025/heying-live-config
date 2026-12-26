#!/usr/bin/env python3
"""Refresh Heying TV live fallbacks from public iptv-org M3U lists.

The Android TV app polls config.json at runtime (via jsDelivr / raw GitHub).
This script runs in GitHub Actions every 6 hours, maps public channel names to
Heying channel ids, validates candidate HLS URLs, and commits config.json only
when the validated fallback map changes.
"""
import concurrent.futures
import datetime
import json
import pathlib
import re
import sys

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
M3U_URLS = [
    "https://iptv-org.github.io/iptv/countries/cn.m3u",
    "https://iptv-org.github.io/iptv/languages/zho.m3u",
    "https://cdn.jsdelivr.net/gh/Fanmingming/Live@main/tv/m3u/index.m3u",
    "https://cdn.jsdelivr.net/gh/Fanmingming/Live@main/tv/m3u/itv.m3u",
    "https://cdn.jsdelivr.net/gh/suxuang/myIPTV@main/ipv4.m3u",
    "https://cdn.jsdelivr.net/gh/best-fan/iptv-sources@main/cn_cctv.m3u8",
    "https://cdn.jsdelivr.net/gh/best-fan/iptv-sources@main/cn_province.m3u8",
    "https://cdn.jsdelivr.net/gh/WangMCweijia/m3u-auto@main/out/live.m3u",
]
UA = "Mozilla/5.0 (Linux; Android 11; HeyingTV) AppleWebKit/537.36 Chrome/131 Safari/537.36"

CHANNEL_PATTERNS = {
    "zb-cctv1": r"CCTV[\s\-_]?0?1(?!\d)",
    "zb-cctv2": r"CCTV[\s\-_]?0?2(?!\d)",
    "zb-cctv3": r"CCTV[\s\-_]?0?3(?!\d)",
    "zb-cctv4": r"CCTV[\s\-_]?0?4(?!K|\d)",
    "zb-cctv5": r"CCTV[\s\-_]?0?5(?!\s*\+|\d)",
    "zb-cctv5p": r"CCTV[\s\-_]?0?5\s*\+",
    "zb-cctv6": r"CCTV[\s\-_]?0?6(?!\d)",
    "zb-cctv7": r"CCTV[\s\-_]?0?7(?!\d)",
    "zb-cctv8": r"CCTV[\s\-_]?0?8(?!K|\d)",
    "zb-cctv9": r"CCTV[\s\-_]?0?9(?!\d)",
    "zb-cctv10": r"CCTV[\s\-_]?10(?!\d)",
    "zb-cctv11": r"CCTV[\s\-_]?11(?!\d)",
    "zb-cctv12": r"CCTV[\s\-_]?12(?!\d)",
    "zb-cctv13": r"CCTV[\s\-_]?13(?!\d)",
    "zb-cctv14": r"CCTV[\s\-_]?14(?!\d)",
    "zb-cctv15": r"CCTV[\s\-_]?15(?!\d)",
    "zb-cctv16": r"CCTV[\s\-_]?16(?!\d)",
    "zb-cctv17": r"CCTV[\s\-_]?17(?!\d)",
    "zb-cgtn": r"CGTN",
    "zb-cetv1": r"CETV[\s\-_]?0?1(?!\d)",
    "zb-zjws": r"浙江卫视",
    "zb-dfws": r"东方卫视",
    "zb-gdws": r"广东卫视",
    "zb-szws": r"深圳卫视",
    "zb-sdws": r"山东卫视",
    "zb-lnws": r"辽宁卫视",
    "zb-cqws": r"重庆卫视",
    "zb-hljws": r"黑龙江卫视",
    "zb-jlws": r"吉林卫视",
    "zb-sxws": r"山西卫视",
    "zb-jxws": r"江西卫视",
    "zb-gsws": r"甘肃卫视",
    "zb-nmgws": r"内蒙古卫视",
    "zb-nxws": r"宁夏卫视",
    "zb-qhws": r"青海卫视",
    "zb-xjws": r"新疆卫视",
    "zb-xzws": r"西藏卫视",
    "zb-ybws": r"延边卫视",
    "zb-dnws": r"东南卫视",
    "zb-hxws": r"海峡卫视",
    "zb-xmws": r"厦门卫视",
    "zb-ssws": r"三沙卫视",
    "zb-btws": r"兵团卫视",
    "zb-nlws": r"农林卫视",
}
COMPILED = {key: re.compile(pattern, re.IGNORECASE) for key, pattern in CHANNEL_PATTERNS.items()}


def fetch_m3u(url):
    response = requests.get(url, timeout=25, headers={"User-Agent": UA})
    response.raise_for_status()
    text = response.text
    if "#EXTM3U" not in text[:200]:
        raise RuntimeError("not an M3U playlist")
    return text


def parse_entries(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    entries = []
    for index, line in enumerate(lines):
        if not line.startswith("#EXTINF"):
            continue
        name = line.rsplit(",", 1)[-1].strip()
        url = lines[index + 1].strip() if index + 1 < len(lines) else ""
        if not url or url.startswith("#"):
            continue
        if not url.lower().startswith(("http://", "https://")):
            continue
        entries.append((name, url))
    return entries


def matches(channel_id, name):
    if channel_id.startswith("zb-cctv"):
        # Keep each pattern narrow so CCTV-1 never captures CCTV-10/11/12...
        return bool(COMPILED[channel_id].search(name))
    return bool(COMPILED[channel_id].search(name))


def validate_url(url):
    try:
        with requests.get(url, timeout=(4, 7), headers={"User-Agent": UA}, stream=True, allow_redirects=True) as response:
            if response.status_code not in (200, 206):
                return False
            data = b""
            for chunk in response.iter_content(4096):
                data += chunk
                if len(data) >= 4096:
                    break
            text = data.decode("utf-8", "ignore")
            return "#EXTM3U" in text or "#EXT-X-" in text
    except Exception:
        return False


def main():
    old = {}
    if CONFIG_PATH.exists():
        try:
            old = json.loads(CONFIG_PATH.read_text("utf-8"))
        except Exception:
            old = {}
    entries = []
    errors = []
    for url in M3U_URLS:
        try:
            got = parse_entries(fetch_m3u(url))
            entries.extend(got)
            print(f"parsed {len(got)} entries from {url}")
        except Exception as error:
            errors.append(f"{url}: {error}")
            print(f"WARN {url}: {error}")
    if not entries:
        print("No source list reachable; preserving existing config.", file=sys.stderr)
        print("\n".join(errors), file=sys.stderr)
        return 0

    candidates = {key: [] for key in CHANNEL_PATTERNS}
    for name, url in entries:
        for channel_id in CHANNEL_PATTERNS:
            if url in candidates[channel_id]:
                continue
            if matches(channel_id, name):
                candidates[channel_id].append(url)

    urls = sorted({u for values in candidates.values() for u in values})
    print(f"unique candidate urls: {len(urls)}")
    valid = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        for url, ok in zip(urls, pool.map(validate_url, urls)):
            if ok:
                valid.add(url)
    print(f"validated reachable playlists: {len(valid)}/{len(urls)}")

    fallbacks = {}
    for channel_id, values in candidates.items():
        good = [url for url in values if url in valid]
        # Prefer HTTPS, keep a deterministic order, cap at 4 per channel.
        good.sort(key=lambda u: (not u.startswith("https://"), u))
        good = good[:4]
        if good:
            fallbacks[channel_id] = good

    # Curated/domestic fallbacks are validated from the operator's China-side
    # network and may be unreachable from GitHub's US runner. Keep every prior
    # fallback first; only append newly validated fallbacks into remaining slots.
    previous = old.get("fallbacks") if isinstance(old.get("fallbacks"), dict) else {}
    merged = {}
    for channel_id in CHANNEL_PATTERNS:
        kept = []
        for url in list(previous.get(channel_id, []) or []) + list(fallbacks.get(channel_id, []) or []):
            if not isinstance(url, str) or not url.startswith(("http://", "https://")) or url in kept:
                continue
            if len(kept) < 4:
                kept.append(url)
        if kept:
            merged[channel_id] = kept
    fallbacks = merged

    config = {
        "version": int(datetime.datetime.now(datetime.timezone.utc).timestamp()),
        "healthIntervalMinutes": 5,
        "channels": old.get("channels", []) if isinstance(old.get("channels"), list) else [],
        "fallbacks": {k: v for k, v in fallbacks.items() if v},
    }
    old_compare = {k: old.get(k) for k in ("channels", "fallbacks")}
    new_compare = {k: config.get(k) for k in ("channels", "fallbacks")}
    if old_compare == new_compare:
        print("fallback map unchanged; config.json stays as is")
        return 0
    CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"updated config.json: {len(config['fallbacks'])} channels with fallbacks, version={config['version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
