#!/usr/bin/env python3
"""
gettube.py (v3.5.0) - Clean, cross-distro CLI YouTube, YouTube Music,
and hierarchical Channel Backup downloader with live in-place (pacman-style)
progress and average speed display.
"""

__version__ = "3.5.0"

import argparse
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

try:
    import yt_dlp
except ImportError:
    yt_dlp = None


class C:
    R = "\033[0;31m"
    G = "\033[0;32m"
    Y = "\033[1;33m"
    B = "\033[0;34m"
    CY = "\033[0;36m"
    BD = "\033[1m"
    DM = "\033[2m"
    NC = "\033[0m"


class LiveDisplay:
    """
    Thread-safe live in-place terminal updater (like a clock / pacman).
    - Single/multi-row interactive TTY: updates each active download row in place.
    - Non-TTY (pipes / log files): falls back cleanly to plain lines.
    """

    def __init__(self, enabled: bool = True):
        self.tty = enabled and sys.stdout.isatty()
        self.lock = threading.Lock()
        self._rows: List[str] = []       # ordered list of active tags
        self._texts: Dict[str, str] = {} # tag -> rendered line

    def print_line(self, msg: str, stream=sys.stdout) -> None:
        """Print a permanent line cleanly above any active live rows."""
        with self.lock:
            if self.tty and self._rows and stream is sys.stdout:
                n = len(self._rows)
                sys.stdout.write(f"\033[{n}A\r\033[K{msg}\n")
                for tag in self._rows:
                    sys.stdout.write(f"\r\033[K{self._texts[tag]}\n")
                sys.stdout.flush()
            else:
                print(msg, file=stream, flush=True)

    def update(self, tag: str, line: str) -> None:
        """Update an active download's row in place without printing a new line."""
        if not self.tty:
            return
        with self.lock:
            if tag not in self._texts:
                self._rows.append(tag)
                self._texts[tag] = line
                sys.stdout.write(f"\r\033[K{line}\n")
                sys.stdout.flush()
            else:
                idx = self._rows.index(tag)
                self._texts[tag] = line
                up = len(self._rows) - idx
                sys.stdout.write(f"\033[{up}A\r\033[K{line}\033[{up}B\r")
                sys.stdout.flush()

    def finish(self, tag: str, final_line: str) -> None:
        """Replace an active row with its permanent final line and free the slot."""
        with self.lock:
            if not self.tty or tag not in self._texts:
                print(final_line, flush=True)
                return
            self._rows.remove(tag)
            del self._texts[tag]
            n_left = len(self._rows)
            # Jump to top of active block, write final line, redraw remaining active rows
            sys.stdout.write(f"\033[{n_left + 1}A\r\033[K{final_line}\n")
            for t in self._rows:
                sys.stdout.write(f"\r\033[K{self._texts[t]}\n")
            sys.stdout.write("\r\033[K")
            sys.stdout.flush()


DISPLAY = LiveDisplay()


def out(msg: str, stream=sys.stdout) -> None:
    DISPLAY.print_line(msg, stream=stream)


def sanitize(name: str, max_len: int = 80, fallback: str = "Untitled") -> str:
    """Sanitize reserved filesystem characters while preserving UTF-8 scripts."""
    if not name:
        return fallback
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().strip(".")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip().strip(".")
    return cleaned if cleaned else fallback


def fmt_speed(bps: Optional[float]) -> str:
    if not bps or bps <= 0:
        return "0.0 B/s"
    for unit in ("B/s", "KiB/s", "MiB/s", "GiB/s"):
        if bps < 1024.0 or unit == "GiB/s":
            return f"{bps:.1f} {unit}"
        bps /= 1024.0
    return "0.0 B/s"


def fmt_bytes(size: Optional[float]) -> str:
    if not size or size <= 0:
        return "0 B"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024.0 or unit == "TiB":
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return "0 B"


def is_yt_music(url: str) -> bool:
    return "music.youtube.com" in url.lower()


def base_channel_url(raw_url: str) -> str:
    parsed = urlparse(raw_url.strip())
    path = parsed.path.rstrip("/")
    path = re.sub(r"/(videos|shorts|streams|playlists|featured|community)$", "", path, flags=re.IGNORECASE)
    return f"{parsed.scheme or 'https'}://{parsed.netloc or 'www.youtube.com'}{path}"


def channel_tabs(raw_url: str, content_type: str) -> List[Tuple[str, str]]:
    base = base_channel_url(raw_url)
    ct = content_type.lower()
    if ct == "videos":
        return [("Videos", f"{base}/videos")]
    if ct == "shorts":
        return [("Shorts", f"{base}/shorts")]
    return [("Videos", f"{base}/videos"), ("Shorts", f"{base}/shorts")]


class QuietLogger:
    def __init__(self, prefix: str = ""):
        self.prefix = prefix

    def debug(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        pass

    def error(self, msg: str) -> None:
        clean = msg.replace("ERROR:", "").strip()
        out(f"{C.R}{self.prefix}[Error] {clean}{C.NC}", stream=sys.stderr)


def print_version() -> None:
    ytdlp_ver = getattr(yt_dlp.version, "__version__", "missing") if yt_dlp else "missing"
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    engine = "aria2c+native" if shutil.which("aria2c") else "native"
    print(f"gettube {__version__} (yt-dlp: {ytdlp_ver}, Python: {py_ver}, engine: {engine})")


def check_deps() -> int:
    missing = False
    if yt_dlp is not None:
        print(f"  {C.G}[OK]{C.NC} yt-dlp ({getattr(yt_dlp.version, '__version__', 'unknown')})")
    else:
        print(f"  {C.R}[MISSING]{C.NC} yt-dlp")
        missing = True

    if shutil.which("ffmpeg"):
        print(f"  {C.G}[OK]{C.NC} ffmpeg")
    else:
        print(f"  {C.R}[MISSING]{C.NC} ffmpeg")
        missing = True

    if shutil.which("aria2c"):
        print(f"  {C.G}[OK]{C.NC} aria2c (optional)")
    else:
        print(f"  {C.Y}[OPT]{C.NC} aria2c not found (using native)")

    return 1 if missing else 0


def install_self(source_path: Optional[str] = None) -> None:
    src = Path(source_path if source_path else __file__).resolve()
    target = Path("/usr/local/bin/gettube")
    if not src.is_file():
        print(f"{C.R}[Error] File not found: {src}{C.NC}", file=sys.stderr)
        sys.exit(1)
    try:
        shutil.copy2(src, target)
        target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"{C.G}✔ Installed gettube v{__version__} -> {target}{C.NC}")
    except PermissionError:
        res = subprocess.run(["sudo", "install", "-m", "755", str(src), str(target)])
        if res.returncode == 0:
            print(f"{C.G}✔ Installed gettube v{__version__} -> {target}{C.NC}")
        else:
            print(f"{C.R}[Error] Install failed.{C.NC}", file=sys.stderr)
            sys.exit(1)
    sys.exit(0)


def build_format(quality: str, audio_only: bool) -> str:
    if audio_only:
        return "bestaudio/best"
    q = quality.lower().strip()
    if q == "best":
        return "bestvideo+bestaudio/best"
    if q == "worst":
        return "worstvideo+worstaudio/worst"
    if q.isdigit():
        return (
            f"bestvideo[height<={q}]+bestaudio/"
            f"bestvideo[width<={q}][height>{q}]+bestaudio/"
            f"best[height<={q}]/best"
        )
    return "bestvideo+bestaudio/best"


def build_ydl_opts(args: argparse.Namespace, dest_dir: Path, prefix: str = "") -> Dict[str, Any]:
    opts: Dict[str, Any] = {
        "format": build_format(args.quality, args.audio),
        "windowsfilenames": True,
        "ignoreerrors": True,
        "no_mtime": True,
        "concurrent_fragment_downloads": args.channels,
        "logger": QuietLogger(prefix),
        "noprogress": True,
        "postprocessors": [],
    }
    if args.cookies:
        opts["cookiesfrombrowser"] = (args.cookies,)
    if not args.no_archive:
        opts["download_archive"] = str(dest_dir / ".gettube_archive.txt")

    if args.audio:
        opts["postprocessors"].append({"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "0"})
        opts["postprocessors"].append({"key": "FFmpegMetadata"})
    else:
        opts["merge_output_format"] = "mp4"

    if not args.no_cover:
        opts["writethumbnail"] = True
        opts["postprocessors"].append({"key": "EmbedThumbnail"})

    if shutil.which("aria2c") and args.channels > 1:
        opts["external_downloader"] = "aria2c"
        opts["external_downloader_args"] = {
            "aria2c": [
                "-x", str(args.channels),
                "-s", str(args.channels),
                "-k", "1M",
                "--summary-interval=0",
                "--show-console-readout=false",
                "--console-log-level=error",
            ]
        }
    return opts


def load_archive(archive_file: Path) -> set:
    ids = set()
    if archive_file.is_file():
        try:
            for line in archive_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = line.strip().split()
                if len(parts) >= 2:
                    ids.add(parts[1])
        except OSError:
            pass
    return ids


def extract_stream_size(info: Dict[str, Any]) -> int:
    dur = float(info.get("duration") or 0)
    size = info.get("filesize") or info.get("filesize_approx") or 0
    if size and size > 0:
        return int(size)

    req = info.get("requested_formats") or []
    if req:
        total = 0
        for fmt in req:
            fs = fmt.get("filesize") or fmt.get("filesize_approx") or 0
            if not fs and dur > 0:
                tbr = fmt.get("tbr") or fmt.get("vbr") or fmt.get("abr") or 0
                if tbr > 0:
                    fs = (tbr * 1000 / 8.0) * dur
            total += int(fs)
        if total > 0:
            return total

    tbr = info.get("tbr") or info.get("vbr") or info.get("abr") or 0
    if tbr > 0 and dur > 0:
        return int((tbr * 1000 / 8.0) * dur)
    return 0


def build_playlist_map(raw_url: str, cookies: Optional[str]) -> Dict[str, Tuple[str, int]]:
    base = base_channel_url(raw_url)
    flat_opts: Dict[str, Any] = {
        "extract_flat": "in_playlist",
        "ignoreerrors": True,
        "logger": QuietLogger(),
    }
    if cookies:
        flat_opts["cookiesfrombrowser"] = (cookies,)

    vmap: Dict[str, Tuple[str, int]] = {}
    try:
        with yt_dlp.YoutubeDL(flat_opts) as ydl:
            pl_tab = ydl.extract_info(f"{base}/playlists", download=False)
        if not pl_tab or not pl_tab.get("entries"):
            return vmap
        playlists = [p for p in pl_tab["entries"] if p and (p.get("url") or p.get("id"))]

        def fetch(pl: Dict[str, Any]) -> Tuple[str, List[str]]:
            title = pl.get("title") or "Playlist"
            url = pl.get("url") or f"https://www.youtube.com/playlist?list={pl.get('id')}"
            try:
                with yt_dlp.YoutubeDL(flat_opts) as ydl:
                    pinfo = ydl.extract_info(url, download=False)
                vids = [v["id"] for v in (pinfo.get("entries") or []) if v and v.get("id")]
                return title, vids
            except Exception:
                return title, []

        with ThreadPoolExecutor(max_workers=4) as ex:
            for title, vids in ex.map(fetch, playlists):
                for pos, vid in enumerate(vids, start=1):
                    vmap.setdefault(vid, (title, pos))
    except Exception:
        pass
    return vmap


def resolve_entries(args: argparse.Namespace) -> Tuple[str, List[Dict[str, Any]]]:
    music = is_yt_music(args.link)
    host = "https://music.youtube.com" if music else "https://www.youtube.com"

    if args.channel:
        tabs = channel_tabs(args.link, args.type)
        ch_name = "Channel"
        entries: List[Dict[str, Any]] = []
        idx = 1

        pl_map: Dict[str, Tuple[str, int]] = {}
        if args.type in ("videos", "all") and not args.no_subfolder:
            pl_map = build_playlist_map(args.link, args.cookies)

        for label, url in tabs:
            opts: Dict[str, Any] = {"extract_flat": "in_playlist", "ignoreerrors": True, "logger": QuietLogger()}
            if args.cookies:
                opts["cookiesfrombrowser"] = (args.cookies,)
            if args.items:
                opts["playlist_items"] = args.items

            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
            if not info:
                continue

            raw_ch = info.get("channel") or info.get("uploader") or info.get("title") or ch_name
            ch_name = re.sub(r"\s*-\s*(Videos|Shorts|Streams)$", "", raw_ch, flags=re.IGNORECASE).strip()

            for e in info.get("entries") or []:
                if not e:
                    continue
                vid = e.get("id") or "N/A"
                iurl = e.get("url") or e.get("webpage_url")
                if iurl and not iurl.startswith("http"):
                    iurl = f"https://www.youtube.com/watch?v={iurl}"
                elif not iurl and vid != "N/A":
                    iurl = f"https://www.youtube.com/watch?v={vid}"

                pl_name, pl_pos = ("", idx)
                if label == "Videos" and vid in pl_map:
                    pl_name, pl_pos = pl_map[vid]

                entries.append({
                    "index": idx,
                    "pl_index": pl_pos,
                    "id": vid,
                    "title": e.get("title") or f"{label}_{idx}",
                    "duration": e.get("duration_string") or "N/A",
                    "duration_sec": e.get("duration") or 0,
                    "url": iurl,
                    "category": label,
                    "playlist_name": pl_name,
                })
                idx += 1
        return ch_name, entries

    opts = {"extract_flat": "in_playlist", "noplaylist": not args.playlist, "ignoreerrors": True, "logger": QuietLogger()}
    if args.cookies:
        opts["cookiesfrombrowser"] = (args.cookies,)
    if args.playlist and args.items:
        opts["playlist_items"] = args.items

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(args.link, download=False)
    if not info:
        return "Playlist", []

    if "entries" in info and info["entries"] is not None:
        pl_title = info.get("title") or ("Album" if music else "Playlist")
        res = []
        for idx, e in enumerate(info["entries"], start=1):
            if not e:
                continue
            iurl = e.get("url") or e.get("webpage_url")
            if iurl and not iurl.startswith("http"):
                iurl = f"{host}/watch?v={iurl}"
            res.append({
                "index": e.get("playlist_index") or idx,
                "pl_index": e.get("playlist_index") or idx,
                "id": e.get("id") or "N/A",
                "title": e.get("title") or f"Track_{idx}",
                "duration": e.get("duration_string") or "N/A",
                "duration_sec": e.get("duration") or 0,
                "url": iurl,
                "category": "",
                "playlist_name": "",
            })
        return pl_title, res

    return "Single", [{
        "index": 1,
        "pl_index": 1,
        "id": info.get("id") or "N/A",
        "title": info.get("title") or "Media",
        "duration": info.get("duration_string") or "N/A",
        "duration_sec": info.get("duration") or 0,
        "url": info.get("webpage_url") or args.link,
        "category": "",
        "playlist_name": "",
    }]


def estimate_size(entries: List[Dict[str, Any]], args: argparse.Namespace, archived: set) -> Tuple[int, int, int, bool]:
    pending = [e for e in entries if e["id"] not in archived]
    skipped = len(entries) - len(pending)
    if not pending:
        return 0, skipped, 0, True

    sample = pending[:min(len(pending), 10)]
    probe_opts: Dict[str, Any] = {
        "format": build_format(args.quality, args.audio),
        "noplaylist": True,
        "ignoreerrors": True,
        "logger": QuietLogger(),
    }
    if args.cookies:
        probe_opts["cookiesfrombrowser"] = (args.cookies,)

    def probe(item: Dict[str, Any]) -> Tuple[int, int]:
        try:
            with yt_dlp.YoutubeDL(probe_opts) as ydl:
                info = ydl.extract_info(item["url"], download=False)
            if not info:
                return 0, int(item.get("duration_sec") or 0)
            dur = int(info.get("duration") or item.get("duration_sec") or 0)
            if dur > 0 and not item.get("duration_sec"):
                item["duration_sec"] = dur
            return extract_stream_size(info), dur
        except Exception:
            return 0, int(item.get("duration_sec") or 0)

    p_bytes, p_dur, valid = 0, 0, 0
    with ThreadPoolExecutor(max_workers=min(5, len(sample))) as ex:
        for sz, dur in ex.map(probe, sample):
            if sz > 0:
                p_bytes += sz
                p_dur += max(dur, 1)
                valid += 1

    if len(sample) == len(pending) and valid == len(pending):
        return len(pending), skipped, p_bytes, True

    known_durs = [e.get("duration_sec") or 0 for e in pending if (e.get("duration_sec") or 0) > 0]
    if valid > 0 and len(known_durs) == len(pending) and p_dur > 0:
        return len(pending), skipped, int((p_bytes / p_dur) * sum(known_durs)), False
    if valid > 0:
        return len(pending), skipped, int((p_bytes / valid) * len(pending)), False

    fallback = 3 * 1024 * 1024 if args.audio else (8 * 1024 * 1024 if args.type == "shorts" else 45 * 1024 * 1024)
    return len(pending), skipped, len(pending) * fallback, False


def confirm_backup(
    title: str,
    entries: List[Dict[str, Any]],
    pending: int,
    skipped: int,
    total_bytes: int,
    is_exact: bool,
    auto_yes: bool,
) -> bool:
    v_cnt = sum(1 for e in entries if e.get("category") == "Videos")
    s_cnt = sum(1 for e in entries if e.get("category") == "Shorts")
    p_cnt = len({e["playlist_name"] for e in entries if e.get("playlist_name")})
    approx = "" if is_exact else "~"

    detail = f"{v_cnt} videos ({p_cnt} playlists), {s_cnt} shorts" if (v_cnt or s_cnt) else f"{pending} items"
    skip_txt = f", {skipped} archived" if skipped else ""
    print(f"{C.B}Channel:{C.NC} {title} — {detail}{skip_txt}")
    print(f"{C.B}Size:{C.NC}    {C.G}{C.BD}{approx}{fmt_bytes(total_bytes)}{C.NC}")

    if pending == 0:
        print(f"{C.G}✔ Nothing new to download.{C.NC}")
        return False
    if auto_yes:
        return True
    try:
        return input(f"{C.Y}Proceed? [y/N]: {C.NC}").strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        print("")
        return False


def save_description(info: Dict[str, Any], base_name: str, item_dir: Path, is_batch: bool, tag: str) -> None:
    desc = (info.get("description") or "").strip() or "(No description available)"
    desc_dir = (item_dir / "Descriptions") if is_batch else item_dir
    desc_dir.mkdir(parents=True, exist_ok=True)
    try:
        (desc_dir / f"{base_name}.txt").write_text(desc, encoding="utf-8")
    except OSError as exc:
        out(f"{C.Y}{tag} [Warn] Description save failed: {exc}{C.NC}", stream=sys.stderr)


def disk_bytes(item_dir: Path, base_name: str) -> int:
    total = 0
    try:
        for p in item_dir.iterdir():
            if p.is_file() and p.name.startswith(base_name) and not p.name.endswith((".aria2", ".txt", ".jpg", ".webp", ".png")):
                total += p.stat().st_size
    except OSError:
        pass
    return total


def download_entry(
    entry: Dict[str, Any],
    args: argparse.Namespace,
    base_dest: Path,
    target_dir: Path,
    is_batch: bool,
) -> bool:
    idx = entry["index"]
    pl_idx = entry.get("pl_index") or idx
    raw_title = entry["title"]
    url = entry["url"]
    category = entry.get("category", "")
    pl_name = entry.get("playlist_name", "")
    tag = f"[#{idx:02d}]"
    short = sanitize(raw_title, max_len=28)

    item_dir = target_dir
    if args.channel and not args.no_subfolder:
        if args.type == "all" and category:
            item_dir = target_dir / category
        if pl_name:
            item_dir = item_dir / sanitize(pl_name, max_len=args.length, fallback="Playlist")
        item_dir.mkdir(parents=True, exist_ok=True)

    safe_title = sanitize(raw_title, max_len=args.length)
    if args.number:
        base_name = f"{pl_idx:02d} - {safe_title}" if (args.channel and pl_name) else (
            f"{idx:03d} - {safe_title}" if args.channel else f"{idx:02d} - {safe_title}"
        )
    else:
        base_name = safe_title

    opts = build_ydl_opts(args, base_dest, prefix=f"{tag} ")
    opts["outtmpl"] = str(item_dir / f"{base_name}.%(ext)s")
    opts["noplaylist"] = True

    use_aria2 = shutil.which("aria2c") is not None and args.channels > 1
    show_live = not args.no_progress

    if show_live:
        DISPLAY.update(tag, f"{C.CY}{tag} ⬇{C.NC} {short:<28} |   0% | avg: 0.0 B/s")
    else:
        out(f"{C.CY}{tag} ⬇{C.NC} {short}")

    m_lock = threading.Lock()
    stop_mon = threading.Event()
    completed = False
    start_t = time.monotonic()
    est_total_bytes = 0
    total_dl_bytes = 0

    def render_live(pct: float, downloaded_b: int) -> None:
        if not show_live:
            return
        elapsed = max(time.monotonic() - start_t, 0.1)
        avg_bps = downloaded_b / elapsed
        clamped = max(0.0, min(99.0, pct))
        DISPLAY.update(
            tag,
            f"{C.CY}{tag} ⬇{C.NC} {short:<28} | {clamped:3.0f}% | avg: {C.G}{fmt_speed(avg_bps)}{C.NC}",
        )

    # Background .part watcher for aria2c — computes aggregate avg speed only (no per-part spam)
    def aria2_watcher() -> None:
        while not stop_mon.wait(0.5):
            if est_total_bytes <= 0:
                continue
            cur_b = disk_bytes(item_dir, base_name)
            if cur_b > 0:
                render_live((cur_b / est_total_bytes) * 100.0, cur_b)

    def hook(d: Dict[str, Any]) -> None:
        nonlocal completed, total_dl_bytes
        st = d.get("status")
        if st == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or est_total_bytes
            dl = d.get("downloaded_bytes") or 0
            total_dl_bytes = max(total_dl_bytes, dl)
            if total > 0:
                render_live((dl / total) * 100.0, dl)
        elif st == "finished":
            with m_lock:
                if completed:
                    return
                completed = True
            stop_mon.set()
            elapsed = max(time.monotonic() - start_t, 0.01)
            tbytes = d.get("total_bytes") or d.get("downloaded_bytes") or disk_bytes(item_dir, base_name)
            aspd = (tbytes / elapsed) if tbytes > 0 else 0
            DISPLAY.finish(
                tag,
                f"{C.G}{tag} ✔{C.NC} {short:<28} {C.DM}({fmt_bytes(tbytes)} | avg: {fmt_speed(aspd)}){C.NC}",
            )

    opts["progress_hooks"] = [hook]
    mon_thread: Optional[threading.Thread] = None

    try:
        if use_aria2 and show_live:
            try:
                p_opts = dict(opts)
                p_opts["progress_hooks"] = []
                with yt_dlp.YoutubeDL(p_opts) as py:
                    pinfo = py.extract_info(url, download=False)
                if isinstance(pinfo, dict):
                    est_total_bytes = extract_stream_size(pinfo)
            except Exception:
                est_total_bytes = 0
            if est_total_bytes > 0:
                mon_thread = threading.Thread(target=aria2_watcher, daemon=True)
                mon_thread.start()

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if args.description and isinstance(info, dict):
                save_description(info, base_name, item_dir, is_batch, tag)

        stop_mon.set()
        if mon_thread:
            mon_thread.join(timeout=1.0)

        with m_lock:
            if not completed:
                completed = True
                elapsed = max(time.monotonic() - start_t, 0.01)
                fbytes = disk_bytes(item_dir, base_name)
                DISPLAY.finish(
                    tag,
                    f"{C.G}{tag} ✔{C.NC} {short:<28} {C.DM}({fmt_bytes(fbytes)} | avg: {fmt_speed(fbytes / elapsed)}){C.NC}",
                )
        return True
    except Exception as exc:
        stop_mon.set()
        if mon_thread:
            mon_thread.join(timeout=1.0)
        DISPLAY.finish(tag, f"{C.R}{tag} ✖ {short}: {exc}{C.NC}")
        return False


def parse_args() -> argparse.Namespace:
    epilog = (
        "Examples:\n"
        '  gettube -C -L "https://www.youtube.com/@ChannelHandle" --type all -q 1080 -j 3 -n --description -w ~/Backups\n'
        '  gettube -a -m -L "https://www.youtube.com/playlist?list=xxxx" -n --description -w ~/Music\n'
        '  gettube -v -L "https://youtu.be/xxxx" -q 720 --no-progress -w ~/Videos'
    )
    p = argparse.ArgumentParser(
        prog="gettube",
        description="Clean cross-distro CLI YouTube, YouTube Music & Channel Backup downloader.",
        epilog=epilog,
        formatter_class=argparse.RawTextHelpFormatter,
    )

    m = p.add_argument_group("Modes")
    m.add_argument("-v", "--video", action="store_true", help="Single item mode (default)")
    m.add_argument("-a", "--playlist", action="store_true", help="Playlist / Album mode")
    m.add_argument("-C", "--channel", action="store_true", help="Channel backup mode (size estimate + confirm)")
    m.add_argument("--type", choices=["videos", "shorts", "all"], default="videos", help="Channel filter (default: videos)")
    m.add_argument("-m", "--audio", action="store_true", help="Audio-only MP3 + metadata")

    c = p.add_argument_group("Core")
    c.add_argument("-L", "--link", metavar="URL", help="Target URL")
    c.add_argument("-w", "--where", default=".", metavar="PATH", help="Destination folder (default: .)")
    c.add_argument("-q", "--quality", default="best", metavar="Q", help="best, 1080, 720, 480, 360, worst")
    c.add_argument("-p", "--items", default="", metavar="ITEMS", help="Subset e.g. 1-10 or 1,3,5")
    c.add_argument("-n", "--number", action="store_true", help="Sequential numbering prefix")
    c.add_argument("-l", "--length", type=int, default=80, metavar="LEN", help="Max title length (default: 80)")

    s = p.add_argument_group("Speed")
    s.add_argument("-j", "--jobs", type=int, default=1, metavar="N", help="Parallel items (default: 1)")
    s.add_argument("-c", "--channels", type=int, default=4, metavar="N", help="Connections per item (default: 4)")

    e = p.add_argument_group("Options")
    e.add_argument("--no-progress", action="store_true", help="Disable live in-place progress line")
    e.add_argument("--description", action="store_true", help="Save description .txt files")
    e.add_argument("-y", "--yes", action="store_true", help="Skip channel confirmation prompt")
    e.add_argument("--no-subfolder", action="store_true", help="Save directly into -w")
    e.add_argument("--no-archive", action="store_true", help="Disable .gettube_archive.txt")
    e.add_argument("--no-cover", action="store_true", help="Disable thumbnail embedding")
    e.add_argument("--cookies", metavar="BROWSER", help="Load cookies (firefox, chrome, brave, edge)")
    e.add_argument("--dry-run", action="store_true", help="List items without downloading")

    mi = p.add_argument_group("Info")
    mi.add_argument("-V", "--version", action="store_true", help="Show version")
    mi.add_argument("--check", action="store_true", help="Check dependencies")
    mi.add_argument("--install", "--update", nargs="?", const="__SELF__", metavar="FILE", help="Install/update /usr/local/bin/gettube")

    return p.parse_args()


def main() -> None:
    args = parse_args()

    if args.version:
        print_version()
        sys.exit(0)
    if args.check:
        sys.exit(check_deps())
    if args.install is not None:
        install_self(None if args.install == "__SELF__" else args.install)

    if yt_dlp is None:
        print(f"{C.R}[Error] yt_dlp not installed. Run 'gettube --check'.{C.NC}", file=sys.stderr)
        sys.exit(1)
    if not args.link:
        print(f"{C.R}[Error] URL required (-L <URL>).{C.NC}", file=sys.stderr)
        sys.exit(1)
    if args.length <= 0 or args.jobs <= 0 or args.channels <= 0:
        print(f"{C.R}[Error] -l, -j, and -c must be positive integers.{C.NC}", file=sys.stderr)
        sys.exit(1)

    if not args.channel and not args.playlist and not args.video:
        if re.search(r"youtube\.com/(@|channel/|c/|user/)", args.link, re.IGNORECASE):
            args.channel = True

    title, entries = resolve_entries(args)
    if not entries:
        print(f"{C.R}[Error] No downloadable entries found.{C.NC}", file=sys.stderr)
        sys.exit(1)

    if args.dry_run:
        print(f"{C.G}{title}{C.NC} ({len(entries)} items)")
        for item in entries:
            cat = f"[{item['category']}] " if item.get("category") else ""
            pl = f"({item['playlist_name']}) " if item.get("playlist_name") else ""
            print(f"  {item['index']:03d} | {cat}{pl}{item['id']} | {item['duration']:>8} | {item['title']}")
        sys.exit(0)

    base_dest = Path(args.where).expanduser().resolve()
    base_dest.mkdir(parents=True, exist_ok=True)
    is_batch = args.playlist or args.channel

    if is_batch and not args.no_subfolder:
        safe_folder = sanitize(title, max_len=args.length, fallback="Download")
        target_dir = (base_dest / safe_folder / args.type.capitalize()) if (args.channel and args.type in ("videos", "shorts")) else (base_dest / safe_folder)
        target_dir.mkdir(parents=True, exist_ok=True)
    else:
        target_dir = base_dest

    if args.channel:
        archived = set() if args.no_archive else load_archive(base_dest / ".gettube_archive.txt")
        pending, skipped, tbytes, is_exact = estimate_size(entries, args, archived)
        if not confirm_backup(f"{title} ({args.type})", entries, pending, skipped, tbytes, is_exact, args.yes):
            sys.exit(0)

    jobs = args.jobs if (is_batch and len(entries) > 1) else 1
    engine = "aria2c" if (shutil.which("aria2c") and args.channels > 1) else "native"
    mode = f"channel/{args.type}" if args.channel else ("playlist" if args.playlist else "single")
    fmt = "mp3" if args.audio else args.quality

    print(f"{C.B}gettube v{__version__}{C.NC} | {mode} | {fmt} | {len(entries)} item(s) | j={jobs} c={args.channels} ({engine}) -> {target_dir}")

    failures = 0
    if jobs > 1:
        with ThreadPoolExecutor(max_workers=jobs) as ex:
            for ok in as_completed([ex.submit(download_entry, e, args, base_dest, target_dir, is_batch) for e in entries]):
                if not ok.result():
                    failures += 1
    else:
        for e in entries:
            if not download_entry(e, args, base_dest, target_dir, is_batch):
                failures += 1

    if failures == 0:
        print(f"{C.G}✔ Done.{C.NC}")
        sys.exit(0)
    print(f"{C.Y}⚠ Done ({failures} failed/skipped).{C.NC}", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
