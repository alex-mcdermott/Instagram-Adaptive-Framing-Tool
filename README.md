# Instagram Adaptive Framing Tool

Add a clean, even **white or black border** to your photos so that **any shape of photo fits Instagram without being cropped**: wide landscapes, squares, portraits and tall phone shots. It works on **Windows and macOS** and processes whole batches at once.

![Before and after examples with a white frame](docs/images/examples-white.png)

![Before and after examples with a black frame](docs/images/examples-black.png)

---

## Contents

- [How it works](#how-it-works)
- [Download](#download)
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
| **Mac with Apple Silicon** (M1, M2, M3, M4…) | [Instagram-Adaptive-Framing-Tool-macOS-Apple-Silicon.zip](https://github.com/alex-mcdermott/Instagram-Adaptive-Framing-Tool/releases/latest/download/Instagram-Adaptive-Framing-Tool-macOS-Apple-Silicon.zip) |
| **Mac with an Intel processor** | [Instagram-Adaptive-Framing-Tool-macOS-Intel.zip](https://github.com/alex-mcdermott/Instagram-Adaptive-Framing-Tool/releases/latest/download/Instagram-Adaptive-Framing-Tool-macOS-Intel.zip) |

> **Which Mac do I have?** Click the Apple menu  > **About This Mac**. If it says **Chip: Apple M…**, download the Apple Silicon version. If it says **Processor: …Intel…**, download the Intel version.

You don't need to install anything else. Everything the app needs is included.

---

## Using it on Windows

### 1. Unzip the download

1. Open your **Downloads** folder.
2. Right-click **Instagram-Adaptive-Framing-Tool-Windows.zip** and choose **Extract All…**, then click **Extract**.
3. Move the extracted **Instagram Adaptive Framing Tool** folder somewhere handy, such as your Desktop or Documents.

Inside you'll find **Add White Frame.exe** and **Add Black Frame.exe**.

### 2. The first time you open it

Windows may show a blue box saying **"Windows protected your PC"**. This happens because the app is free and isn't registered with Microsoft. Click **More info**, then **Run anyway**. You only need to do this once for each app.

### 3. Frame your photos

You can use either of these methods.

**Option A: drag and drop (quickest)**

1. In File Explorer, select one or more photos, or a whole folder of photos.
2. Drag them onto **Add White Frame.exe** or **Add Black Frame.exe** and let go.
3. A window opens and shows each photo as it's framed. When it says **Finished**, press **Enter** to close it.

**Option B: guided mode**

1. Double-click **Add White Frame.exe** or **Add Black Frame.exe**. A window opens with instructions.
2. Drag your photos (or a folder) from File Explorer **into that window** and let go. Their file paths will appear.
3. Press **Enter**.
4. When it's finished, press **Enter** again to open the folder with your framed photos.
5. Drop in more photos to keep going, or type **q** and press **Enter** to finish.

> **Tip:** To make dragging easier, right-click an app and choose **Send to > Desktop (create shortcut)**. You can drop photos onto the shortcut too.

---

## Using it on a Mac

### 1. Unzip the download

1. Open your **Downloads** folder in Finder.
2. Double-click the **.zip** file you downloaded. A folder called **Instagram Adaptive Framing Tool** appears.
3. Move that folder somewhere handy, such as **Applications** or **Documents**.

Inside you'll find **Add White Frame** and **Add Black Frame**.

### 2. The first time: allow the apps to open

macOS blocks apps downloaded from the internet that aren't registered with Apple, so you need to allow each app once:

1. Double-click **Add White Frame**. macOS says it can't be opened, or that Apple could not verify it. Click **Done** (or **OK**).
2. Open **System Settings** and click **Privacy & Security** in the sidebar.
3. Scroll down to the **Security** section. Next to the message about "Add White Frame", click **Open Anyway**, then confirm with your password or Touch ID.
4. If you want to use **Add Black Frame** too, repeat these steps for it.

<details>
<summary><b>Comfortable with Terminal? Allow both apps in one go</b></summary>

Open **Terminal**, type the following (with a space at the end), drag the **Instagram Adaptive Framing Tool** folder into the Terminal window, and press **Enter**:

```bash
xattr -dr com.apple.quarantine 
```

</details>

### 3. Frame your photos

1. Double-click **Add White Frame** or **Add Black Frame**. A **Terminal** window opens with instructions. (It can take a few seconds to start the first time.)
2. Drag your photos (or a whole folder) from Finder **into the Terminal window** and let go. Their file paths will appear.
3. Press **Return**.
4. When it's finished, press **Return** again to open the folder with your framed photos in Finder.
5. Drop in more photos to keep going, or type **q** and press **Return** to finish. You can then close the Terminal window.

> **Using the Photos app?** First drag the photos out of Photos into a folder in Finder (or use **File > Export**), then drag them into the Terminal window.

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
| TIFF (`.tif`, `.tiff`) | TIFF |
| WebP (`.webp`) | WebP |
| HEIC / HEIF (`.heic`, `.heif`, iPhone photos) | JPEG |
| AVIF (`.avif`) | JPEG |

If you frame the same photo again, the earlier framed copy is replaced. When you drop a folder, photos already inside a `Framed - …` folder are skipped.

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
<summary><b>Mac: "bad CPU type in executable"</b></summary>

You downloaded the version for the other kind of Mac. Check **Apple menu  > About This Mac** and download the matching version.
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

The workflow builds **Add White Frame** and **Add Black Frame** for Windows, macOS (Apple Silicon) and macOS (Intel), then attaches the zip files to a new release. You can also start it by hand from the **Actions** tab to test a build without publishing it.

To build locally:

```bash
python -m pip install -r requirements.txt pyinstaller
pyinstaller --onefile --console --name "Add White Frame" --collect-all pillow_heif frame_white.py
```

### Note on Git

This repository uses Git's **SHA-256** object format. Cloning it needs Git 2.30 or newer; Git detects the format automatically when you clone.
