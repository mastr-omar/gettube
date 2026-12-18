# gettube

**gettube** is a fast, clean, cross-distro CLI downloader for **YouTube**, **YouTube Music**, and full **Channel Backups**, powered by `yt-dlp` with optional `aria2c` acceleration.

It features a minimal live in-place terminal display that updates download progress and cumulative average speed (`avg`) on fixed rows—without log spam or per-part speed clutter.

![Version](https://img.shields.io/badge/version-3.5.0-blue)
![Python](https://img.shields.io/badge/python-3.8+-green)
![Platform](https://img.shields.io/badge/platform-Linux-lightgrey)
![License](https://img.shields.io/badge/license-MIT-orange)

---

## Features

- **Multiple Modes:**
  - Single video or audio (`-v`)
  - Playlists & albums (`-a`), including subsets (`-p 1-10` or `-p 1,3,5`)
  - **Hierarchical Channel Backup (`-C`)** with `--type videos`, `--type shorts`, or `--type all`
- **Smart Size Estimation & Confirmation:**
  - Before downloading a channel, `gettube` scans the content, skips already-archived videos, estimates the total download size (using bitrate × duration fallback for Shorts), and prompts for confirmation `[y/N]` (skip with `-y`).
- **Automatic Folder Organization:**
  - Separates channel `Videos/` and `Shorts/`.
  - Automatically maps channel playlists and places long-form videos into subfolders named after their playlist.
- **Live In-Place Progress Display (`v3.5.0`):**
  - Uses ANSI cursor codes with thread locking to update active downloads in place on fixed terminal rows.
  - Displays clean **cumulative average speed (`avg`)** instead of noisy per-part speeds.
  - Automatically falls back to plain line-by-line output when redirected to a file or non-TTY pipe.
- **Description Archiving (`--description`):**
  - Saves each video's description as a UTF-8 `.txt` file matching the video filename (including sequential numbering `-n`).
  - Stored alongside single videos, or neatly inside a `Descriptions/` subfolder for playlists and channels.
- **Audio & Metadata (`-m`):**
  - Extracts MP3 audio with embedded metadata and cover art (`--no-cover` to disable).
- **Cross-Distro & Optional Acceleration:**
  - Uses `aria2c` silently in the background when installed for faster multi-connection downloads.
  - Automatically falls back to `yt-dlp`'s native engine if `aria2c` is not installed.
- **Resume & Duplicate Tracking:**
  - Tracks downloaded IDs in `.gettube_archive.txt` (`--no-archive` to disable).
- **Unicode-Safe Filenames:**
  - Sanitizes reserved filesystem characters while preserving Arabic, Turkish, CJK, and other scripts.

---

## Requirements

- **Python 3.8+**
- **yt-dlp** (Python module)
- **ffmpeg** (for merging video/audio and MP3 conversion)
- **aria2c** *(optional — enables multi-connection acceleration)*

### Installing Dependencies

**Arch Linux:**
```bash
sudo pacman -S python python-yt-dlp ffmpeg aria2
