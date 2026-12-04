# Instagram Adaptive Framing Tool

Add a clean, even **white or black border** to your photos so that **any shape of photo fits Instagram without being cropped**: wide landscapes, squares, portraits and tall phone shots. It works on **Windows and macOS** and processes whole batches at once.

![Before and after examples with a white frame](docs/images/examples-white.png)

![Before and after examples with a black frame](docs/images/examples-black.png)

---

## Contents

- [How it works](#how-it-works)
- [Download](#download)
- [Using with Capture One](#using-with-capture-one)
- [Using it on Windows](#using-it-on-windows)
- [Using it on a Mac](#using-it-on-a-mac)
- [Where your framed photos go](#where-your-framed-photos-go)
- [Posting to Instagram](#posting-to-instagram)
- [Troubleshooting](#troubleshooting)
- [Running from source (Python)](#running-from-source-python)
- [Command-line options](#command-line-options)
- [For developers](#for-developers)

---

## How it works

![Diagram showing the two framing rules](docs/images/how-it-works.png)

The tool follows two simple rules:

1. **Photos from wide landscape up to 3:4 portrait get an even border.**
   The border is **8% of the photo's shorter side** and is exactly the same thickness on all four sides. This covers landscape (3:2, 16:9…), square (1:1) and portrait photos such as 4:5 and 3:4.

2. **Photos taller and thinner than 3:4 get a 3:4 frame.**
   Examples are 2:3 portraits straight from the camera, 9:16 phone photos and vertical panoramas. The 8% border is kept on the top and bottom, and **extra width is added to the sides** so the whole frame is exactly **3:4**, the tallest shape Instagram shows. Nothing is cut off the top or bottom of your photo.

The photo is always centred, and **your original files are never changed**. The framed copies:

- keep the photo's **colour profile** (for example Adobe RGB or Display P3) and **camera information** (EXIF),
- are rotated correctly, even if your camera stored the photo sideways with a rotation flag,
- have their **file date set to the date the photo was taken**, so they sort correctly in your photo library,
- are saved at high quality (JPEG quality 95, full colour resolution).

There are two versions of the app: **Add White Frame** and **Add Black Frame**.

---

## Download

Go to the **[latest release](https://github.com/alex-mcdermott/Instagram-Adaptive-Framing-Tool/releases/latest)** and download the file for your computer:

| Your computer | Download |
|---|---|
| **Windows 10 or 11** | [Instagram-Adaptive-Framing-Tool-Windows.zip](https://github.com/alex-mcdermott/Instagram-Adaptive-Framing-Tool/releases/latest/download/Instagram-Adaptive-Framing-Tool-Windows.zip) |
| **macOS (Apple Silicon — M1, M2, M3, M4…)** | [Instagram-Adaptive-Framing-Tool-macOS.zip](https://github.com/alex-mcdermott/Instagram-Adaptive-Framing-Tool/releases/latest/download/Instagram-Adaptive-Framing-Tool-macOS.zip) |

You don't need to install anything else. Everything the app needs is included.

---

## Using with Capture One

Both **Add White Frame** and **Add Black Frame** are native standalone executables (**`.app`** bundles on macOS, **`.exe`** apps on Windows) that run quietly in the background without flashing terminal windows or stealing focus from Capture One:

1. **Export Recipe (recommended for batches):**
   - In Capture One's **Exporter**, select or create your Instagram JPEG/TIFF export recipe.
   - Under the **File** tab, set **Open With** to **`Add White Frame.app`** / **`Add Black Frame.app`** (macOS) or click **Browse…** and pick **`Add White Frame.exe`** / **`Add Black Frame.exe`** (Windows).
   - Every exported photo automatically gets a framed version saved inside **`Framed - White`** or **`Framed - Black`** right in your export folder.
2. **Single photo from the browser:**
   - For **RAW** files: right-click the photo → **Edit With** → pick **Add White Frame** or **Add Black Frame** (so Capture One renders a JPEG/TIFF first).
   - For already-exported **JPEGs / TIFFs**: right-click → **Open With** → pick **Add White Frame** or **Add Black Frame**.


> **Runs quietly in the background (Mac):** after the first photo arrives through **Open With**, **Add White Frame** / **Add Black Frame** stays running in the background with no window or Dock icon, so the next photo from an export can never be missed. To quit it, double-click the app and click **Quit**, or log out. If you install a newer version, quit the old one first (or restart).

---

## Using it on Windows

### 1. Unzip the download

1. Open your **Downloads** folder.
2. Right-click **Instagram-Adaptive-Framing-Tool-Windows.zip** and choose **Extract All…**, then click **Extract**.
3. Move the extracted **Instagram Adaptive Framing Tool** folder somewhere permanent, such as your Documents or Desktop.

Inside you'll find **Add White Frame.exe**, **Add Black Frame.exe**, and **Install Right-Click Menu.bat**.

### 2. The first time you open it

Windows may show a blue box saying **"Windows protected your PC"**. This happens because the app is free and isn't registered with Microsoft. Click **More info**, then **Run anyway**. You only need to do this once for each app.

### 3. Frame your photos

You can use whichever method you prefer:

**Option A: Right-click menu (easiest once set up)**

1. Double-click **Install Right-Click Menu.bat** (or open either app and click **Add to Right-Click Menu**).
2. In File Explorer, select one or more photos and right-click them:
   - **Windows 11:** click **Show more options** (or hold **Shift** while right-clicking), then click **Add White Frame** or **Add Black Frame**.
   - **Windows 10:** click **Add White Frame** or **Add Black Frame** directly.
3. To remove the right-click options later, double-click **Remove Right-Click Menu.bat**. *(If you move the app folder later, run **Install Right-Click Menu.bat** again.)*

**Option B: Drag and drop**

1. In File Explorer, select one or more photos, or a whole folder of photos.
2. Drag them onto **Add White Frame.exe** or **Add Black Frame.exe** and let go. Your framed copies are saved straight into `Framed - White` or `Framed - Black`.

**Option C: App window**

1. Double-click **Add White Frame.exe** or **Add Black Frame.exe** to open the app window.
2. Click **Choose Photos…** or **Choose Folder…**, and open the output folder with one click when finished.

> **Tip:** Right-click an app and choose **Send to > Desktop (create shortcut)** to keep a drop target on your Desktop.

---

## Using it on a Mac

### 1. Unzip the download

1. Open your **Downloads** folder in Finder.
2. Double-click **Instagram-Adaptive-Framing-Tool-macOS.zip**. A folder called **Instagram Adaptive Framing Tool** appears.
3. Move that folder (or drag **Add White Frame.app** and **Add Black Frame.app**) into **Applications** or **Documents**. If your Mac account isn't an administrator, use the **Applications** folder inside your home folder instead.

Inside you'll find **Add White Frame.app**, **Add Black Frame.app**, and **Install Right-Click Menu.command**.

### 2. The first time: allow the apps to open

macOS blocks apps downloaded from the internet that aren't registered with Apple, so you need to allow them once:

1. Double-click **Add White Frame.app** (or **Install Right-Click Menu.command**). macOS says it can't be opened, or that Apple could not verify it. Click **Done** (or **OK**).
2. Open **System Settings** and click **Privacy & Security** in the sidebar.
3. Scroll down to the **Security** section. Next to the message about what you clicked, click **Open Anyway**, then confirm with your password or Touch ID.

<details>
<summary><b>Comfortable with Terminal? Allow the whole folder in one go</b></summary>

Open **Terminal**, type the following (with a space at the end), drag the **Instagram Adaptive Framing Tool** folder into the Terminal window, and press **Return**:

```bash
xattr -dr com.apple.quarantine 
```

</details>

### 3. Frame your photos

<p align="center">
  <img src="docs/images/mac-app-window.png" width="465" alt="The Add White Frame app window on macOS, with White/Black border options, Choose Photos and Choose Folder buttons, and Add/Remove Right-Click Menu buttons">
</p>

**Option A: Right-click in Finder (Quick Actions)**

1. Open **Add White Frame.app** and click **Add to Right-Click Menu** (or double-click **Install Right-Click Menu.command**). This unblocks both apps and adds **Add White Frame** and **Add Black Frame** to Finder's Quick Actions.
2. In Finder, select one or more photos, **right-click** (or Control-click) them, point to **Quick Actions**, and choose **Add White Frame** or **Add Black Frame** (or use **Open With**).
3. macOS shows a notification as soon as your framed photos are saved next to the originals.
4. To remove the Quick Actions later, click **Remove Right-Click Menu** inside the app or double-click **Remove Right-Click Menu.command**.

**Option B: Drag and drop or App window**

1. Drag one or more photos (or a folder) onto **Add White Frame.app** or **Add Black Frame.app** in Finder or the Dock, **or**
2. Double-click **Add White Frame.app** or **Add Black Frame.app** to open its window and click **Choose Photos…** or **Choose Folder…**.

> **Using the Photos app?** First drag the photos out of Photos into a folder in Finder (or use **File > Export**), then frame them.

---

## Where your framed photos go

Framed photos are saved in a new folder **next to your original photos**:

```
My Holiday/
├── IMG_0001.jpg
├── IMG_0002.heic
├── Framed - White/
│   ├── IMG_0001_framed.jpg
│   └── IMG_0002_framed.jpg
└── Framed - Black/
    └── ...
```

| Your photo | Saved as |
|---|---|
| JPEG (`.jpg`, `.jpeg`) | JPEG |
| PNG (`.png`) | PNG (transparent areas are filled with the frame colour) |
| TIFF (`.tif`, `.tiff`) | TIFF (8-bit; 16-bit TIFFs are saved as 8-bit, which is all Instagram shows) |
| WebP (`.webp`) | WebP |
| HEIC / HEIF (`.heic`, `.heif`, iPhone photos) | JPEG |
| AVIF (`.avif`) | JPEG |

If you frame the same photo again, the earlier framed copy is replaced. When you drop a folder, photos already inside a `Framed - …` folder are skipped.

If two photos share a name but not a type (for example `IMG_0001.jpg` and `IMG_0001.heic`), both are kept: the second is saved as `IMG_0001_heic_framed.jpg`.

---

## Posting to Instagram

Post the framed photo as usual. On the preview screen, check that Instagram is showing the **whole frame** and not a square crop. If it's cropped, tap the **crop/expand** button in the corner of the preview. Because the framed photo is never taller than 3:4, Instagram can show all of it with nothing cut off.

---

## Troubleshooting

<details>
<summary><b>Windows: "Windows protected your PC"</b></summary>

Click **More info** > **Run anyway**. This appears because the app isn't registered with Microsoft. It's safe to run, and all of the code is in this repository.
</details>

<details>
<summary><b>Mac: "cannot be opened" or "Apple could not verify…"</b></summary>

Follow the steps in [allow the apps to open](#2-the-first-time-allow-the-apps-to-open). On older versions of macOS you can also **right-click** (or Control-click) the app, choose **Open**, then click **Open** again.
</details>

<details>
<summary><b>Right-click menu options aren't showing up</b></summary>

- **Windows 11:** Windows hides custom right-click options behind **Show more options** (or hold **Shift** while right-clicking). Make sure you're right-clicking an image file, not a folder.
- **Mac:** Make sure you're right-clicking an image file in Finder and pointing to **Quick Actions**. If they still don't appear, check **System Settings > General > Login Items & Extensions > Finder** (or **Privacy & Security > Extensions > Finder** on older macOS) and ensure **Add White Frame** and **Add Black Frame** are ticked.
</details>

<details>
<summary><b>Nothing happens when I drag photos into the window</b></summary>

Drop the photos onto the **text area** of the window, then press **Enter**. On Windows, dragging into a window doesn't work if the app was started with **Run as administrator**, so open it normally. You can also drag photos directly onto the app's icon instead (Windows only).
</details>

<details>
<summary><b>"no date taken in file, so file date not changed"</b></summary>

The photo doesn't contain a "date taken" (common for screenshots and edited exports). It's still framed. Only the file's date is left as the current time.
</details>

<details>
<summary><b>"Skipped (unsupported file type)"</b></summary>

Only the photo types listed in [Where your framed photos go](#where-your-framed-photos-go) are supported. RAW files (`.CR3`, `.NEF`, `.ARW`, `.DNG`…) need to be exported to JPEG or TIFF first.
</details>

---

## Running from source (Python)

If you'd rather not use the ready-made apps, or there isn't one for your computer, you can run the tool with Python 3.9 or newer.

1. Install **Python 3** from [python.org](https://www.python.org/downloads/). On Windows, tick **"Add python.exe to PATH"** during setup.
2. On this page, click the green **Code** button > **Download ZIP**, then unzip it.
3. Open the unzipped folder and run a launcher:
   - **Windows:** double-click **`Add White Frame (Windows).bat`** or **`Add Black Frame (Windows).bat`**. You can also drag photos onto them.
   - **Mac:** double-click **`Add White Frame (Mac).command`** or **`Add Black Frame (Mac).command`**. If macOS blocks it, allow it the same way as [the apps](#2-the-first-time-allow-the-apps-to-open).

The first run takes a minute while it sets up a private Python environment (a `.venv` folder) and installs [Pillow](https://python-pillow.org/) and [pillow-heif](https://github.com/bigcat88/pillow_heif). After that, it starts straight away.

---

## Command-line options

You can also run the tool from a terminal and use it in scripts:

```bash
python adaptive_frame.py [photos or folders...] [options]
```

| Option | What it does |
|---|---|
| `-c white`, `-c black` | Frame colour. If you leave it out, the tool asks. |
| `-b 8` | Border size as a percentage of the photo's shorter side (default `8`). |
| `-o FOLDER` | Save all framed photos in this folder instead of a `Framed - …` folder next to each photo. |
| `--no-pause` | Don't wait for Enter at the end (useful in scripts). |
| `--pause-on-error` | Close automatically when everything succeeds; wait for Enter only if something fails. |
| `--install-context-menu` | Add **Add White Frame** and **Add Black Frame** to File Explorer (Windows) or Finder Quick Actions (macOS). |
| `--uninstall-context-menu` | Remove those right-click menu options. |
| `--version` | Show the version number. |

Examples:

```bash
# Frame every photo in a folder with a black border, without any prompts
python adaptive_frame.py ~/Pictures/Holiday -c black --no-pause

# Thinner 5% white border, saved to a specific folder
python adaptive_frame.py photo1.jpg photo2.heic -c white -b 5 -o ~/Desktop/Instagram
```

Run with no photos for the guided mode. `frame_white.py` and `frame_black.py` are the same tool with the colour already chosen.

---

## For developers

### Project layout

| File | Purpose |
|---|---|
| `adaptive_frame.py` | All of the framing logic, guided mode and command-line interface |
| `frame_white.py`, `frame_black.py` | Entry points with the colour preset (used to build the two apps) |
| `Add … Frame (Windows).bat`, `Add … Frame (Mac).command` | Double-click launchers for running from source |
| `packaging/` | "How to use" text files included in the downloads |
| `.github/workflows/release.yml` | Builds the Windows and macOS apps and publishes releases |
| `docs/images/` | Images used in this README |

### The framing maths

For a photo `w × h` pixels with border percentage `p`:

```
border  = round(min(w, h) × p / 100)
frame_w = w + 2 × border
frame_h = h + 2 × border
if frame_w / frame_h < 3/4:          # thinner than 3:4
    frame_w = round(frame_h × 3/4)   # widen to exactly 3:4
```

The photo is then centred on a `frame_w × frame_h` canvas of the frame colour.

### Building the apps

The apps are built with [PyInstaller](https://pyinstaller.org/) by GitHub Actions. To publish a new version, push a tag that starts with `v`:

```bash
git tag v1.0.1
git push origin v1.0.1
```

The workflow builds **Add White Frame** and **Add Black Frame** for Windows and macOS (Apple Silicon), then attaches the zip files to a new release. You can also start it by hand from the **Actions** tab to test a build without publishing it.

To build locally:

```bash
python -m pip install -r requirements.txt pyinstaller
python packaging/build_apps.py
```

### Note on Git

This repository uses Git's **SHA-256** object format. Cloning it needs Git 2.30 or newer; Git detects the format automatically when you clone.

---

## License

Released under the [MIT License](LICENSE).
