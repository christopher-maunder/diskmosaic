# DiskMosaic

See what's filling your disk, on **macOS and Linux**. DiskMosaic scans a folder and shows it three ways at once:

- **Folder tree**: every folder and file, sortable by size, share of its parent, item count, file count or last change.
- **File types**: each extension with its color, total size, share and file count.
- **Tile map**: every file drawn as a tile sized by how much space it takes, colored by file type and grouped by folder.

Clicking anything in one view selects it in the others. Picking a file type outlines all its tiles in the map.

![DiskMosaic window](docs/screenshot.png)

## Features

- Fast background scan with live progress and a Stop button.
- Stays on one filesystem by default, never follows symlinks, and counts hard-linked files once.
- On Linux it skips `/proc`, `/sys`, `/dev` and `/run`. On macOS it treats the system and data volumes as one disk, so scanning `/` doesn't count `/Users` twice.
- Counts the space each file really takes on disk, so sparse files such as Docker and virtual machine disk images aren't counted at their full nominal size. To count file length instead, untick **Count Space Used on Disk** in the Scan Options menu, or use `--length` on the command line.
- Online-only files and folders from iCloud Drive, Google Drive, Dropbox and other cloud services aren't downloaded or counted, since they aren't on the disk. If a folder can't be read completely, the scan marks it and carries on.
- Double-click a folder (in the tree or the map) to zoom the map into it. **Up** and **Whole scan** step back out.
- Right-click any item: Open, Reveal in Finder / File Manager, Copy Path, Move to Trash, Delete Permanently.
- Deleting always asks first, with the item's size and path, and Cancel is the default button. Move to Trash is recoverable; Delete Permanently says it can't be undone. DiskMosaic refuses to delete the scanned folder itself or system folders such as `/`, your home folder, `/usr` or `/Applications`.
- Free space on the disk is shown in the status bar.
- Command line extras: a text summary and a headless PNG of the map.

## System requirements

| Download | Runs on |
| --- | --- |
| `macos-arm64.dmg` | Apple silicon Macs with **macOS 14.4 (Sonoma) or later** |
| `macos-x86_64.dmg` | Intel Macs with **macOS 14.4 (Sonoma) or later** |
| `linux-x86_64.tar.gz` | 64-bit Intel and AMD PCs with **glibc 2.35 or later**: Ubuntu 22.04, Debian 12, Fedora 36, Linux Mint 21 or newer |
| `linux-aarch64.tar.gz` | ARM64 machines with **glibc 2.39 or later**: Ubuntu 24.04, Debian 13, Fedora 40, RHEL 10 or newer |

**glibc** is the system C library every Linux program depends on. A program built against a newer glibc won't start on an older system. Run `ldd --version` to see yours, and `uname -m` to see whether you need the `x86_64` or `aarch64` download.

- **Linux x86_64:** RHEL, Rocky and AlmaLinux 9 (glibc 2.34) are too old.
- **Linux ARM64:** needs a newer system than x86_64, because Qt only publishes its ARM64 Linux libraries for glibc 2.39 and newer. Raspberry Pi OS based on Debian 12 (glibc 2.36) and Ubuntu 22.04 on ARM are too old.
- **Linux desktop:** needs an X11 or Wayland desktop. On a minimal system you may need `libxcb-cursor0` (Debian, Ubuntu) or `xcb-util-cursor` (Fedora).
- **Older systems:** run DiskMosaic from source instead (see Run it below). That needs Python 3.9 or newer and a PySide6 version that supports your system.

Every build is checked against these limits (`packaging/check_requirements.py`), so a newer Qt, Python or build machine can't quietly raise them.

## Full Disk Access (macOS)

macOS protects many places in your home folder: Desktop, Documents, Downloads, iCloud Drive, each cloud storage provider, Mail, Messages, the Photos library and other apps' data. Without permission, macOS asks separately before an app opens each one, so scanning your home folder or the whole disk would mean prompt after prompt.

**Full Disk Access** covers all of them at once. Only you can turn it on:

1. When a scan would reach protected folders, DiskMosaic asks once and offers **Open Full Disk Access Settings**.
2. Turn on DiskMosaic in the list. If it isn't there, drag it in from the Finder window DiskMosaic opens.
3. Quit and reopen DiskMosaic when macOS offers to.

Or choose **Scan Without Them**: DiskMosaic leaves those folders alone, so macOS doesn't prompt, and shows them as needing Full Disk Access. **Help ▸ Full Disk Access** brings the explanation back.

Full Disk Access stays on when you update DiskMosaic, because every build is signed with the same certificate (see Signing below). Unsigned builds would look like a new app to macOS after each update.

## Run it

The easiest way is a ready-made build for macOS or Linux (see Installing a build below). On a Mac with Homebrew: `brew install --cask christopher-maunder/tap/diskmosaic`. To run from source instead, you need Python 3.9 or newer. Everything else comes from `pip`.

### macOS

```
cd diskmosaic
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m diskmosaic ~
```

When run from source, DiskMosaic has the permissions of your Terminal app. To scan protected places, give Terminal **Full Disk Access** (see Full Disk Access below).

### Linux

```
cd diskmosaic
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m diskmosaic ~
```

Qt needs a few system libraries. On Debian or Ubuntu, if the window doesn't open:

```
sudo apt install libxcb-cursor0 libegl1 libxkbcommon-x11-0
```

On Fedora: `sudo dnf install xcb-util-cursor`. Reveal in File Manager works with Nautilus, Dolphin, Nemo, Caja and other file managers that support the freedesktop `FileManager1` interface; otherwise it opens the containing folder.

### Without a folder

`python -m diskmosaic` with no folder opens a folder picker. You can also install it as a command with `pip install .` and run `diskmosaic`.

## Command line

```
python -m diskmosaic --summary /usr                         # biggest items and file types
python -m diskmosaic --render map.png --size 1600x1000 ~    # save the tile map as a picture
python -m diskmosaic --summary --length --top 20 /          # count file length, show 20 rows
```

Here is `/usr` from a Linux machine rendered with `--render`:

![Tile map of /usr](docs/treemap-usr.png)

## Keyboard

| Action | macOS | Linux |
| --- | --- | --- |
| Scan folder | ⌘O | Ctrl+O |
| Rescan | ⇧⌘R / F5 | Ctrl+Shift+R / F5 |
| Stop scan | Esc | Esc |
| Zoom into / out of folder | ⌘+ / ⌘− | Ctrl++ / Ctrl+− |
| Reveal in Finder / File Manager | ⌘R | Ctrl+R |
| Move to Trash | ⌘⌫ | Delete |
| Delete permanently | ⇧⌦ | Shift+Delete |

## Tests

```
python -m unittest discover -s tests
```

The tests cover the scanner (totals, hard links, symlinks, unreadable folders), removing items from the tree, file-type stats, and the treemap layout and hit-testing.

## Building the apps

`packaging/build.sh` makes a standalone app for the machine it runs on, with Python and Qt bundled, so the people you give it to don't need Python:

- **macOS:** `dist/DiskMosaic-<version>-macos-<arch>.dmg` with `DiskMosaic.app` inside (arm64 on Apple silicon, x86_64 on Intel).
- **Linux:** `dist/DiskMosaic-<version>-linux-<arch>.tar.gz` with the app, a menu entry and `install-linux.sh` (x86_64 on Intel and AMD PCs, aarch64 on ARM64 machines).

```
python3 -m venv .venv && source .venv/bin/activate
bash packaging/build.sh
```

The builds use the exact tool versions in `packaging/constraints.txt` (Qt for Python, PyInstaller), so every release is built the same way. To upgrade one, change it there in a `fix/` pull request and let CI build and test every platform.

### Signing (macOS)

macOS remembers permissions such as Full Disk Access per app identity. `packaging/build.sh` signs the app with a self-made certificate so every build has the same identity. The certificate was made once with `packaging/make_signing_cert.sh`, which keeps it in `~/.diskmosaic-signing` (back that folder up) and stores it as the GitHub secrets `MACOS_SIGNING_P12` and `MACOS_SIGNING_PASSWORD` for CI. CI fails a macOS build that isn't signed with it. Without the certificate, a local build is signed ad-hoc and prints a warning.

A new certificate means granting Full Disk Access once more. Because it isn't an Apple Developer ID, other people's Macs still show the "Open Anyway" step the first time.

### Making changes and releases

**Branches.** Every change goes on its own branch and reaches `main` through a pull request. Name the branch after the kind of change:

| Branch | Kind of change | Version bump |
| --- | --- | --- |
| `fix/short-name` | bug fix | 0.1.2 → 0.1.3 |
| `feature/short-name` | minor change or new function | 0.1.2 → 0.2.0 |
| `major/short-name` | major overhaul | 0.1.2 → 1.0.0 |

```
git switch -c fix/scan-timeout
# ...make the change, commit...
git push -u origin fix/scan-timeout
gh pr create --fill
```

Pull requests run the tests and fail if the branch isn't named this way.

**Build numbers.** `.github/workflows/build.yml` builds the macOS (Apple silicon and Intel) and Linux (x86_64 and ARM64) apps on every push to `main` and to `fix/`, `feature/` and `major/` branches. Each run gets a build number, the UTC time it started as `YYYYMMDD.HHMMSS`, shared by all four apps. Between releases the version is the last release plus that build number and the commit, for example `0.1.2+20261206.041530.abc1234`, so every build can be told apart. `DiskMosaic --version` and the About box show it, and the downloads (from the run's Artifacts) are named with it.

**Releases.** Merged changes collect on `main` until you decide to release. Then either click **Actions ▸ Build ▸ Run workflow** on `main` with **release** ticked, or run:

```
bash packaging/release.sh
```

GitHub looks at the pull requests merged into `main` since the last release and bumps the version by the biggest change among them. It builds the four apps with that version, tags the release `vX.Y.Z` and publishes it with the apps attached. To choose the bump yourself, pick it in the **bump** menu or run `bash packaging/release.sh feature` (or `fix`, `major`).

The version lives only in the release tags. Nothing is committed to `main` for a release, and `packaging/versioning.py` works out every version and build number.

### Weekly maintenance

Once a week a scheduled Claude Code task runs the `diskmosaic-weekly-maintenance` skill in `.claude/skills/diskmosaic-weekly-maintenance/`. It uses `packaging/maintenance.py` to check every package the builds install for known vulnerabilities (CVEs, from the OSV database that pip-audit also uses) and for newer versions. Updates within the current major version go in through a `fix/maintenance-…` pull request, and once CI passes on all four builds they're merged and released as a patch version (for example 0.2.0 → 0.2.1). New major versions, vulnerabilities that need one, GitHub Action upgrades and CI deprecation warnings are reported for a person instead. To check by hand:

```
python packaging/maintenance.py check
```

The skill is also published as a Claude plugin from this repository: in the Claude app, open **Plugins ▸ Add**, add the marketplace `christopher-maunder/diskmosaic`, and install **diskmosaic-maintenance**. It stays in step with the skill on `main`.

### Installing a build

**macOS with Homebrew:**

```
brew install --cask christopher-maunder/tap/diskmosaic
```

Update with `brew upgrade --cask diskmosaic`. The [tap](https://github.com/christopher-maunder/homebrew-tap) picks up each new release automatically within a few hours.

**macOS without Homebrew:** open the `.dmg` and drag DiskMosaic to Applications. The app isn't signed with an Apple Developer ID, so the first time macOS will refuse to open it. Go to System Settings ▸ Privacy & Security and click **Open Anyway**, or run `xattr -dr com.apple.quarantine /Applications/DiskMosaic.app`. To scan protected folders, add DiskMosaic under **Full Disk Access** in the same settings page.

**Linux:** unpack the archive and run the installer, which puts DiskMosaic in your home folder (no sudo) and adds it to the app menu:

```
tar xzf DiskMosaic-<version>-linux-x86_64.tar.gz
cd DiskMosaic-<version>-linux-x86_64
./install-linux.sh
```

On an ARM64 machine (an ARM laptop, server or virtual machine), use the `linux-aarch64` download instead. Run `uname -m` to check: `x86_64` or `aarch64`.

Or run it in place with `./DiskMosaic/DiskMosaic`. Check [System requirements](#system-requirements) for the oldest Linux versions each download runs on.

## How it's built

- `diskmosaic/scanner.py`: the folder scan and size totals (plain Python).
- `diskmosaic/treemap.py`: the squarified treemap layout and fast hit-testing (plain Python).
- `diskmosaic/filetypes.py`: per-extension totals and the color palette.
- `diskmosaic/render.py`: paints the tile map with Qt.
- `diskmosaic/actions.py`: open, reveal, trash and delete for macOS and Linux.
- `diskmosaic/app.py`: the window.
- `diskmosaic/macaccess.py`: the macOS Full Disk Access check and the list of protected folders.
- `packaging/`: the build, signing, versioning and release scripts, PyInstaller spec, icon, Linux installer and the third-party license texts.
- `.github/workflows/build.yml`: tests, builds and releases on GitHub.

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for how branches are named and how changes are released.

## License

DiskMosaic is released under the [MIT License](LICENSE).

The ready-made apps also include Qt and Qt for Python (PySide6), used under the GNU LGPL v3, and Python, under the PSF License. Their license texts are in the app's `licenses` folder (inside `DiskMosaic.app/Contents/Resources` on macOS) and in [packaging/licenses](packaging/licenses), with details in [THIRD-PARTY-NOTICES.txt](packaging/licenses/THIRD-PARTY-NOTICES.txt).
