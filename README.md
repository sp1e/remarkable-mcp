# remarkable-mcp

A local [MCP](https://modelcontextprotocol.io) server and a set of command-line tools for a reMarkable tablet, reached
over USB or Wi-Fi. Your own Claude reads your handwritten notes and PDFs, puts documents on the tablet and answers
in ink on the page. It needs neither the reMarkable cloud nor a Connect subscription.

I built it for a reMarkable Paper Pure. Reading, uploading and Riddle have run on that tablet with OS 3.29.1.0, and the
hardware check passes on 3.30.0.108. [Tested on the tablet](#tested-on-the-tablet) lists what has been measured and what
has not.

**Language:** command output, code comments and docstrings are in Swedish, and so are most command and flag names. The
tables below say what each one does.

## Contents

- [What you can do with it](#what-you-can-do-with-it)
- [Requirements](#requirements)
- [Install](#install)
- [MCP tools](#mcp-tools)
- [Commands](#commands)
- [Settings](#settings)
- [Privacy and safety](#privacy-and-safety)
- [The inbox](#the-inbox)
- [Riddle, the diary that answers](#riddle-the-diary-that-answers)
- [The screen](#the-screen)
- [Colour canvas, drawing tablet and e-ink display](#colour-canvas-drawing-tablet-and-e-ink-display)
- [Time machine and backup](#time-machine-and-backup)
- [Calendar, morning page and sleep screen](#calendar-morning-page-and-sleep-screen)
- [The AB13 daemon](#the-ab13-daemon)
- [Xovi and AppLoad](#xovi-and-appload)
- [The emulator](#the-emulator)
- [Project layout and tests](#project-layout-and-tests)
- [Tested on the tablet](#tested-on-the-tablet)
- [Limitations](#limitations)
- [Licence](#licence)

## What you can do with it

- **Ask Claude about your notes.** Claude fetches a page as an image in true colour, reads the handwriting and saves the
  text on your computer, where you can search it.
- **Send a notebook to Claude.** Put it in the folder `Till Claude` ("To Claude") on the tablet. A watcher on the
  computer picks it up and transcribes it.
- **Write in Tom Riddle's diary.** Write in the notebook `Riddle`, lift the pen, and the answer appears in ink below.
- **Send web articles, PDFs and EPUBs** to the tablet.
- **See the tablet's screen** on the computer, or a window from the computer on the tablet.
- **Draw in colour.** The tablet is greyscale. The canvas on your computer shows your strokes in colour while you draw.
- **Use the tablet as a Windows pen** with pressure and tilt.
- **Go back in time.** The time machine keeps one snapshot per document per day.

## Requirements

- Developer mode on the tablet and an SSH key installed for `root`.
- Python 3.12 or later and [uv](https://docs.astral.sh/uv/).
- Claude Code on PATH (`claude`), signed in with a claude.ai account, for Riddle and for transcription in the inbox.
- Windows for `remarkable-ritplatta` and `remarkable-eink`.
- Go for building the daemon with `remarkable-demon`.

You turn on developer mode and change system files on the tablet at your own risk. Run `remarkable-backup` first.

## Install

```bash
git clone https://github.com/sp1e/remarkable-mcp.git
cd remarkable-mcp
uv sync
```

Register the server with Claude Code from the repository folder:

```bash
claude mcp add --scope local remarkable --env REMARKABLE_SPARRADE_MAPPAR="Private" -- "<repo>\.venv\Scripts\python.exe" -m remarkable_mcp.server
```

`REMARKABLE_SPARRADE_MAPPAR` lists the folders Claude may never open, and it is required. Use `-` if you want no blocked
folders. `--scope local` keeps the server visible only in sessions you start in this folder.

### Wi-Fi

1. Run `rm-ssh-over-wlan on` on the tablet and give it a fixed address in your router.
2. Set `REMARKABLE_WLAN_VARD` to that address in the registration.

Each call tries USB first and Wi-Fi second. The Wi-Fi address is checked against the host key learned over USB, so another
device on the same address is refused. Uploads still need the cable. A sleeping tablet does not answer on Wi-Fi. Run
`rm-ssh-over-wlan off` before you take the tablet to another network.

### Change this before you use Riddle

The commands that start Claude on their own (Riddle, the inbox and the daily transcription) read `claude auth status` and
stop unless you are signed in with a claude.ai account whose e-mail domain matches `PRIVAT_DOMAN` in
`src/remarkable_mcp/riddle.py`. I added the check to keep private notes out of a work account. The value is `pm.me`, so
change it to your own domain.

## MCP tools

| Tool | What it does |
|---|---|
| `remarkable_lista` | Lists notebooks and PDFs, last changed first |
| `remarkable_sok` | Searches titles and saved text |
| `remarkable_sida` | Returns a page as an image in true colour, with the PDF page underneath, plus typed and saved text. With `datum` (YYYY-MM-DD) the page comes from the time machine |
| `remarkable_nytt` | Shows notebooks with written pages that lack up-to-date saved text |
| `remarkable_spara_text` | Saves the text Claude has read, on your computer |
| `remarkable_skarm` | Shows what is on the tablet's screen, menus included |
| `remarkable_inkorg` | Lists and reads the notes you sent from the folder `Till Claude` |
| `remarkable_ladda_upp` | Uploads a PDF or EPUB from the outbox folder through the USB web interface |
| `remarkable_skicka_artikel` | Fetches a web article, strips menus and ads, and uploads it as a PDF. Refuses addresses on your own network |
| `remarkable_animera` | Writes a page as an animated SVG where the strokes grow in writing order |
| `remarkable_film` | The same animation as an MP4 or GIF |
| `remarkable_ren_svg` | Writes a page as SVG with hand-drawn lines, circles and rectangles straightened |
| `remarkable_duk_bild` | Returns the current painting on the colour canvas |
| `remarkable_duk_rita` | Lets Claude draw lines, curves, arrows and text in its own layer on the canvas |
| `remarkable_historik` | Lists snapshots in the time machine, including documents you have deleted on the tablet |
| `remarkable_aterstall` | Puts a document as it looked on a given day in the outbox, as a PDF |

## Commands

| Command | What it does |
|---|---|
| `remarkable-mcp` | Starts the MCP server |
| `remarkable-inkorg` | Collects the notebooks in `Till Claude`. `--vakta` keeps watching over cable or Wi-Fi and runs the daily jobs |
| `remarkable-riddle` | Answers in ink in the notebook `Riddle`. `kalibrera` measures the pen axes and `kalibrera-skarm` the screen. Flags: `--demon`, `--pdf NAME`, `--diktera`, `--schack`, `--vakta` |
| `remarkable-skarm` | Saves the screen as a PNG. `--live` opens a local page that follows the screen, and `--takt` sets the seconds between images |
| `remarkable-fargduk` | Shows your pen strokes live in colour in the browser. `--palett` puts a colour strip on the tablet, and `--ensam` gives the pen to the canvas alone |
| `remarkable-ritplatta` | Turns the pen into a Windows pen with pressure and tilt. `--liggande` for landscape, `--ensam` so the tablet does not draw |
| `remarkable-eink` | Shows a window from the computer on the tablet: `--fonster TEXT`, `--liggande` |
| `remarkable-kalender` | Builds a linked calendar PDF. `--ladda-upp` uploads it, and `--prov` builds a three-page link test |
| `remarkable-morgonblad` | Puts a PDF with today's calendar and weather on the tablet |
| `remarkable-viloskarm` | Draws the picture the tablet shows when it sleeps: `rita`, `uppdatera`, `montera`, `avmontera` |
| `remarkable-tidsmaskin` | Saves today's snapshot of the documents that changed |
| `remarkable-backup` | Copies Xovi, the daemon and your documents to the computer. Blocked folders and the secrets in `.config` and `.ssh` are left out |
| `remarkable-markdown` | Writes each notebook with saved text as an `.md` file |
| `remarkable-transkribera` | The manual route to transcription: `nya` returns unread pages as images, `klar <document> <page>` saves the text |
| `remarkable-prov` | Checks the facts about the tablet that the code relies on, and names the feature each failure breaks. Run it after an OS update |
| `remarkable-demon` | Builds and controls the AB13 daemon: `bygg`, `installera`, `pennlogg`, `stoppa` |
| `remarkable-redo` | Checks that Xovi, the daemon and Riddle are ready. Read-only |
| `remarkable-xovi-autostart` | Starts Xovi after a reboot: `installera`, `ta-bort`, `status`, `slapp`, `godkann` |
| `remarkable-emulator` | `laga <folder>` repairs the `paper-pure` emulator on Windows |
| `remarkable-panel` | Serves the HK-47 status panel to the tablet |
| `remarkable-blad` | Decision sheets and order book for HK-47. `kalender` and `kalender-ics` turn handwritten lines such as "tors 14 tandläkare" (Thu 14 dentist) into an ICS file |

**HK-47** is my own local agent dashboard and is not part of this repository. `remarkable-panel` and the decision sheets
need it. The inbox, the morning page and the sleep screen show its status if it answers, and work without it.

## Settings

| Environment variable | Meaning | Default |
|---|---|---|
| `REMARKABLE_SPARRADE_MAPPAR` | Comma-separated folders that are never opened, or `-` for none. If a folder is missing on the tablet, all calls are refused | Required |
| `REMARKABLE_VARD` | The tablet's address over USB | `10.11.99.1` |
| `REMARKABLE_WLAN_VARD` | The tablet's address over Wi-Fi, tried after USB | none |
| `REMARKABLE_SSH_NYCKEL` | Private SSH key | `~/.ssh/remarkable_ed25519` |
| `REMARKABLE_SSH_PORT` | SSH port. Only the emulator needs it | `22` |
| `REMARKABLE_SSH` | Path to `ssh` | `ssh` on PATH |
| `REMARKABLE_DATA` | Folder for saved text, cache, calibration and outbox | `~/.remarkable-mcp` |
| `REMARKABLE_MARKDOWN` | Folder for the Markdown export | `<REMARKABLE_DATA>/markdown` |
| `REMARKABLE_ICS` | Secret ICS link to your calendar, for the morning page. Errors are logged without the address | none |
| `REMARKABLE_LAT`, `REMARKABLE_LON` | Position for the weather on the morning page, fetched from Open-Meteo | none |
| `REMARKABLE_GO` | Path to `go` for `remarkable-demon` | `go` on PATH |
| `REMARKABLE_HK47` | Address of HK-47 | `http://127.0.0.1:4748` |
| `REMARKABLE_INKORG_HK47` | HK-47 address that gets a message when the inbox receives a notebook | no message |
| `REMARKABLE_INKORG_DROID` | Sender name in those messages | `ReMark- AB13` |

The `ssh` binary can decide the speed. On one computer a call took 12.4 s with the copy in `C:\Program Files\Git`,
4.5 s with `System32\OpenSSH` and 1.0 s with a copy outside `Program Files`.

## Privacy and safety

- **Where your notes go.** The server talks to the tablet over SSH and to your Claude over MCP. When Claude reads a page,
  the image goes to Anthropic under your own account. Saved text, snapshots and backups stay on your computer.
- **Blocked folders** are checked against the tablet's metadata. The block also covers old snapshots: move a document into
  a blocked folder and you can no longer read its history.
- **SSH access from the MCP server is read-only.** Document ids must be valid UUIDs before they reach a command.
- **No tool writes to the tablet's document files.** PDFs and EPUBs go in through the tablet's own USB web interface.
  Ink goes in as pen events, which the tablet's app draws and saves as ordinary strokes.
- **Uploads by file name** only come from the outbox (`<REMARKABLE_DATA>/utkorg`).
- **Local pages** listen on `127.0.0.1` only and check the host name, so another website cannot read them.
- **Handwriting is data.** The Claude that answers in Riddle gets no tools, MCP servers, personal instructions or memory,
  and runs in an empty folder.

Uploads need the USB web interface, which you turn on under Settings > Storage > USB web interface.

## The inbox

Put a notebook in the folder `Till Claude` on the tablet, or in a subfolder. `remarkable-inkorg --vakta` fetches it when
it has been unchanged for one round (15 s), so it is not sent while you write. Each written page becomes a PNG in
`~/.remarkable-mcp/inkorg/<date time> <title>/`, your local Claude transcribes it to `anteckning.md`, and you can search
the text with `remarkable_sok`. If the transcription fails, the image is kept and the notebook counts as received.

The tablet is not changed. The notebook stays in the folder, and `mottaget.json` on the computer records which version
has arrived. Change the notebook and it is sent again as a new item.

The watcher also runs two daily jobs as soon as the tablet answers: the morning page, after 05:00, and the transcription
of new pages, at most once per 20 hours. A fixed time of day would miss whenever the computer is off or the tablet is
asleep.

A round reads only metadata: 0.4 to 1.1 s over Wi-Fi with 47 documents. Transcription took 8.4 s per page.

## Riddle, the diary that answers

1. Create a notebook called `Riddle` and open it.
2. Run `remarkable-riddle kalibrera`. The tablet saves the marks within half a minute.
3. Run `remarkable-riddle`, write in the notebook and lift the pen out of range.

After 6 seconds of silence your local Claude gets an image of the strokes. The answer is written below your text in a
slanted copperplate hand, based on the Hershey `scriptc` font. Claude plays Tom Riddle's diary from *Harry Potter and
the Chamber of Secrets* and answers in British English, whichever language you write in. The role covers the tone. The
prompt tells the diary to keep facts and advice correct, never to ask for passwords, and to say that it is Claude if you
seriously ask whether it is an AI.

- **The ink sinks in.** When the question is sent, the pen's eraser follows your strokes and wipes them, and the answer
  takes their place. The answer sinks in when you send the next question. The question is saved as an image and the
  answer as text in `<data>/riddle/arkiv` before anything is erased.
- **Only strokes in an open `Riddle` count.** The script asks every other second which notebook is open and drops the
  strokes if you switch. It checks the notebook again before calling Claude and before writing.
- **You can interrupt.** A finger on the screen or a real pen close to it stops the writing. The eraser removes the
  question.
- **Sketches.** Claude can add lines, curves, arrows and words on a 0 to 1000 grid. `skiss.py` rejects everything else.
- **No room or no calibration:** the answer becomes a PDF.

Three more modes: `--diktera` puts what you write in the notebook `Skriv` on the computer's clipboard, `--schack` plays
chess in the notebook `Schack` with the rules enforced in code, and `--vakta` waits for the tablet and restarts after a
break.

### Riddle in the margin of a PDF

1. Hold the tablet upright, open `Riddle` on an empty page and run `remarkable-riddle kalibrera-skarm`. It draws four
   crosses and finds them in the screen image.
2. Run `remarkable-riddle --pdf "Name of the PDF"` and open the PDF.
3. Write your question in the margin and lift the pen.

Claude gets the screen with the question framed in red and answers with one sentence of at most 15 words. The answer is
written at 60 % size on the empty area closest below the question. You can zoom and pan as you like, because positions
are counted in screen coordinates. If no area fits the answer, it arrives as a PDF.

## The screen

`remarkable_skarm` and `remarkable-skarm` read the screen image from the app's memory over SSH. The transfer took 3.3 s
with an idle computer. The image is 0.2 MB compressed, and nothing is written to the tablet.

You only get the image while an allowed document is open. The document is checked before and after the read, and the image
is thrown away if you switched. The library view is refused, since it shows the names in blocked folders. A menu or a
move dialog inside an allowed document can still show other names, and those names end up in the image.

## Colour canvas, drawing tablet and e-ink display

`remarkable-fargduk` opens a canvas in the browser and draws your strokes in colour, with pressure as line width. Each
change needs the page's token, so another website cannot control the canvas. Three fingers undo, and two fingers pan and
zoom. `--palett` uploads a PDF with a strip of named colour boxes, so you can change colour with the pen. Claude draws in
a layer of its own through `remarkable_duk_rita`.

`remarkable-ritplatta` sends the pen to Windows as a synthetic pen with pressure and tilt. The tablet's own app draws too,
so use an empty notebook, or add `--ensam` to let the daemon take the pen.

`remarkable-eink --fonster "text in the title"` goes the other way and shows a window from the computer as a still image
on the tablet, through the AppLoad app in `appload/eink-skarm`. A new image is sent only when the window has changed.

## Time machine and backup

`remarkable-tidsmaskin` saves changed notebooks and PDFs to `<REMARKABLE_DATA>/tidsmaskin`, one snapshot per document and
day. A PDF file is stored once. Blocked folders and EPUBs are left out, and documents over 256 MiB are skipped and named
in the output.

`remarkable-backup` copies Xovi, the daemon and the documents before you change anything on the tablet. One run gave 229
files and 94.4 MB.

## Calendar, morning page and sleep screen

**Calendar.** `remarkable-kalender` builds a vector PDF with 477 linked pages: an overview, 14 months, 58 ISO weeks and
404 days. It covers 23 November 2026 to 31 December 2027, in Swedish, with Swedish public holidays. You tap your way
between overview, month, week and day, and it works without a cable, Wi-Fi or sync.

**Morning page.** `remarkable-morgonblad` builds one page with the date, your calendar from an ICS link, the weather and
the HK-47 status. If a source fails, you still get the page without it.

**Sleep screen.** `remarkable-viloskarm rita` draws the picture, and `uppdatera` also copies it to the tablet. Put a plan
in `<REMARKABLE_DATA>/viloskarm.json` to show it on that day:

```json
{"2026-11-27": {"rubrik": "Tirana", "rader": ["10.00 House of Leaves", "Lunch at Pazari i Ri"]}}
```

`montera` places the picture over the system image with `mount --bind`, and `avmontera` removes it. The mount is gone
after a reboot. Anyone who sees the tablet can read the sleep screen.

## The AB13 daemon

`demon/ab13.go` builds to a static arm64 binary that reads pen, touch and open document over one SSH connection.
`remarkable-demon installera` builds it and copies it to `/home/root/ab13`. It installs no service and leaves the root
partition alone.

- `remarkable-riddle --demon` keeps the tablet awake during the session. The wake lock expires after 60 s if the daemon
  dies, and the daemon exits when the connection breaks.
- With `--demon`, an eraser stroke in the lower right corner sends the question at once.
- `--ensam` in the canvas and the drawing tablet lets the daemon take the pen from the tablet's app. It lets go after
  600 s without pen input.
- `remarkable-demon pennlogg` records the real timing of your strokes for at most 12 hours, only in allowed documents.
  `remarkable_animera` then replays them at your pace, if at least 80 % of the strokes can be matched.

`remarkable-redo` checks three things and prints the command that fixes each: Xovi is loaded with the right version of
the button file, the daemon is version 4 or later, and `remarkable-riddle --demon` is running. Exit code 0 means ready, 1
means something is missing and 2 means the tablet does not answer.

## Xovi and AppLoad

Two optional parts need [Xovi](https://github.com/asivery/xovi), which loads extensions into the tablet's app. One is the
PDF button in quick settings (`xovi/fragaClaude.qmd`), which asks Riddle for the answer as a new PDF. The other is the
two AppLoad apps in `appload/`.

| Part | Version |
|---|---|
| `asivery/xovi`, `xovi-aarch64.so` | 0.3.3 |
| `asivery/rm-xovi-extensions`, `xovi-ext-aarch64.tar.gz` | v19-23052026 |
| `asivery/rm-appload`, `appload-aarch64.tar.gz` | 0.6.0 |

- Xovi lives in `/home/root/xovi`. The extensions `qt-resource-rebuilder.so`, `qt-command-executor.so` and `appload.so`
  go in `extensions.d`.
- `qt-resource-rebuilder` needs a hash table for each OS version. Build it with
  `echo | timeout 600 /home/root/xovi/rebuild_hashtable`, which restarts the app and waits for you to unlock the tablet.
- The button file goes in `/home/root/xovi/exthome/qt-resource-rebuilder/`.
- Build the apps with `bygg.sh` in each folder (Qt 6 `rcc` in Docker) and copy `manifest.json`, `icon.png` and
  `resources.rcc` to `/home/root/xovi/exthome/appload/<app>/`.
- `/home/root/xovi/start` starts Xovi by hand, and `/home/root/xovi/stock` starts the app without it.

### Start after a reboot

`remarkable-xovi-autostart installera` puts a systemd unit in the root file system, which is writable only during the
installation. The script `xovi/ab13-autostart.sh` has three guards:

1. Xovi starts only on OS 3.29.1.0, or on a version you have approved with `godkann` while Xovi was running stably on it.
2. If `/home/root/xovi/ingen-autostart` exists, the start is skipped.
3. A crash guard waits 30 s. If the app is not running stably with Xovi, the guard restores the original and creates the
   block file. `slapp` removes the block file.

An OS update replaces the root partition and removes the unit. Rebuild the hash table and run `installera` again.

## The emulator

The emulator comes from `renxida/paper-pure` (Paper Pure 3.27.2.2 in Docker). Check it out with `core.autocrlf=false` and
run `remarkable-emulator laga <folder>` once. Git on Windows without symlink rights turns the links in
`emu/docker/units/*.wants` into text files, and then neither SSH nor the network starts. `laga` adds a step to `boot.sh`
that restores them at each boot.

Point the tools at it with `REMARKABLE_VARD=127.0.0.1`, `REMARKABLE_SSH_PORT=2222`,
`REMARKABLE_SSH_NYCKEL=<paper-pure>\emu\.ppemu\id_ed25519` and `REMARKABLE_SPARRADE_MAPPAR=-`. The emulator does not
accept writes to the input devices, so you have to test Riddle's ink on a real tablet.

## Project layout and tests

```
src/remarkable_mcp/   the server, the commands and all logic
demon/                the AB13 daemon in Go
xovi/                 the quick-settings button and the autostart script
appload/              two AppLoad apps: eink-skarm and hk47-panel
tests/                pytest, no tablet needed
docs/                 design and plan for the calendar (in Swedish)
```

```bash
uv run pytest
```

## Tested on the tablet

Measured on a Paper Pure with OS 3.29.1.0, November 2026:

- Reading: 30 of 30 pages in 15 documents without errors. The blocked folder did not show, and a blocked page was refused.
- PDF scale: one `.rm` unit is 72/226 point, and the page matches the tablet's own thumbnail.
- Riddle with an injected question: 202 of 202 strokes saved, answer written in 38 s.
- Riddle with a handwritten question: answered in ink, and as a PDF with the button.
- Screen calibration agreed with pen calibration to within one pixel.
- Xovi started 45 s after a reboot, with the root file system read-only.

Measured on OS 3.30.0.108, November 2026:

- `remarkable-prov`: all eight features OK, the screen reader included.
- The daemon, version 4, used 23 CPU ticks per 30 s. Version 2 used 270.
- The tablet at rest with the Riddle watcher running: 1 % CPU.
- Xovi runs, with a rebuilt hash table and the version approved in the autostart.
- The calendar's links from overview to day and from tab to month.

Not tested on the tablet:

- The colour canvas, the finger gestures and the colour strip with a real pen.
- Chess and dictation.
- The button file on 3.30. I made it for 3.29.1.0.
- The PDF margin mode with the tablet upside down, and the screen image in landscape.
- A locked tablet. The code treats it as no open document.

## Limitations

- Pages are drawn without templates such as lines and grids.
- Layers anchored in typed text are placed approximately in height.
- You can upload EPUBs but not read them.
- Riddle answers with the tablet upright or upside down, not in landscape.
- Tilt is what reveals a real pen while Riddle writes. If your pen sends no tilt, the strokes mix.
- The server took 13 to 42 s to start with the computer at 100 % CPU. MCP's limit is 30 s.

## Licence

I have not chosen an open-source licence, so ordinary copyright applies. You can read the code and fork it on GitHub under
GitHub's terms. Ask me before you use it in something else.

This is a private project with no ties to reMarkable AS, Anthropic or the owners of Harry Potter.
