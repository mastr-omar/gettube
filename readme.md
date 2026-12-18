```markdown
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
```

**Debian / Ubuntu:**
```bash
sudo apt install python3 python3-pip ffmpeg aria2
pip install -U yt-dlp
```

**Fedora:**
```bash
sudo dnf install python3 ffmpeg aria2
pip install -U yt-dlp
```

---

## Installation

1. Clone the repository:
   ```bash
   git clone [https://github.com/YOUR_USERNAME/gettube.git](https://github.com/YOUR_USERNAME/gettube.git)
   cd gettube
   ```

2. Install `gettube` globally to `/usr/local/bin/gettube`:
   ```bash
   sudo python3 gettube.py --install
   ```

3. Verify the installation and dependencies:
   ```bash
   gettube -V
   gettube --check
   ```

---

## Usage Examples

### 1. Single Video (with description file)
```bash
gettube -v -L "[https://www.youtube.com/watch?v=VIDEO_ID](https://www.youtube.com/watch?v=VIDEO_ID)" -q 1080 --description -w ~/Videos
```

### 2. Audio Only (MP3 + Metadata)
```bash
gettube -v -m -L "[https://music.youtube.com/watch?v=VIDEO_ID](https://music.youtube.com/watch?v=VIDEO_ID)" -w ~/Music
```

### 3. Playlist (Parallel + Numbered + Descriptions)
```bash
gettube -a -L "[https://www.youtube.com/playlist?list=PLAYLIST_ID](https://www.youtube.com/playlist?list=PLAYLIST_ID)" -q 720 -j 3 -n --description -w ~/Videos
```

### 4. Download a Subset of a Playlist
```bash
gettube -a -L "[https://www.youtube.com/playlist?list=PLAYLIST_ID](https://www.youtube.com/playlist?list=PLAYLIST_ID)" -p 1-5,8 -n -w ~/Videos
```

### 5. Full Channel Backup (Videos organized by playlist + Shorts separated)
```bash
gettube -C -L "[https://www.youtube.com/@ChannelHandle](https://www.youtube.com/@ChannelHandle)" --type all -q 1080 -j 3 -n --description -w ~/Backups
```

### 6. Backup Only Channel Shorts (Skip Confirmation)
```bash
gettube -C -L "[https://www.youtube.com/@ChannelHandle](https://www.youtube.com/@ChannelHandle)" --type shorts -j 4 -y -w ~/Backups
```

### 7. Preview Channel or Playlist Without Downloading
```bash
gettube -C -L "[https://www.youtube.com/@ChannelHandle](https://www.youtube.com/@ChannelHandle)" --type all --dry-run
```

---

## Folder Structure (Channel Backup Mode)

When running `-C --type all -n --description`, `gettube` creates the following clean hierarchy:

```text
~/Backups/Channel Name/
├── Shorts/
│   ├── 001 - Short Video Title.mp4
│   └── Descriptions/
│       └── 001 - Short Video Title.txt
└── Videos/
    ├── Playlist Name/
    │   ├── 01 - First Video.mp4
    │   ├── 02 - Second Video.mp4
    │   └── Descriptions/
    │       ├── 01 - First Video.txt
    │       └── 02 - Second Video.txt
    ├── Standalone Video.mp4
    └── Descriptions/
        └── Standalone Video.txt
```

---

## Options Reference

| Flag | Long Flag | Description |
| :--- | :--- | :--- |
| `-v` | `--video` | Single item mode (default) |
| `-a` | `--playlist` | Playlist / Album mode |
| `-C` | `--channel` | Channel backup mode (size estimate + confirmation) |
| | `--type` | Channel content filter: `videos`, `shorts`, or `all` (default: `videos`) |
| `-m` | `--audio` | Audio-only mode (MP3 + metadata) |
| `-L` | `--link URL` | Target YouTube, YouTube Music, or Channel URL (required) |
| `-w` | `--where PATH` | Destination directory (default: `.`) |
| `-q` | `--quality Q` | Video resolution: `best`, `1080`, `720`, `480`, `360`, `worst` (default: `best`) |
| `-p` | `--items ITEMS` | Subset of items to download (e.g., `1-10` or `1,3,5`) |
| `-n` | `--number` | Prepend sequential numbering prefix (`01 - `, `001 - `) |
| `-l` | `--length LEN` | Maximum filename title length in characters (default: `80`) |
| `-j` | `--jobs N` | Number of parallel downloads (default: `1`) |
| `-c` | `--channels N` | Concurrent connections per item (default: `4`) |
| | `--description` | Save each video's description as a UTF-8 `.txt` file |
| | `--no-progress` | Disable live in-place progress rows |
| `-y` | `--yes` | Skip channel backup confirmation prompt |
| | `--no-subfolder` | Save items directly into `-w` without creating subfolders |
| | `--no-archive` | Disable `.gettube_archive.txt` tracking |
| | `--no-cover` | Disable thumbnail embedding |
| | `--cookies BROWSER` | Load cookies from browser (`firefox`, `chrome`, `brave`, `edge`) |
| | `--dry-run` | List items without downloading |
| `-V` | `--version` | Show `gettube`, `yt-dlp`, Python, and engine versions |
| | `--check` | Check required and optional dependencies |
| | `--install` / `--update` | Install or update `/usr/local/bin/gettube` |

---

## Live Output Preview

```text
gettube v3.5.0 | channel/all | 1080 | 12 item(s) | j=2 c=4 (aria2c) -> /home/user/Backups/Channel
[#01] ⬇ Video One Title              |  64% | avg: 2.3 MiB/s
[#02] ⬇ Video Two Title              |  31% | avg: 1.8 MiB/s
```

When a download finishes, its active row turns into a permanent completion line:

```text
[#01] ✔ Video One Title              (45.2 MiB | avg: 2.5 MiB/s)
```

---

## License

This project is licensed under the [MIT License](LICENSE).
```eserving Arabic, Turkish, CJK, and other scripts.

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
