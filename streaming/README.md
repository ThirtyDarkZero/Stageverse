# StageVerse for fans: its own app + streaming in TDZ Distribution

Rob's decision (2026-12-05): **both**.

1. **StageVerse app**: a Windows and Mac app fans download (from TDZ Distribution, then Steam/Epic).
   Best picture, almost no cost per fan.
2. **Watch live in TDZ Distribution**: a `/live/<show>` page that streams the game from a cloud
   graphics server into the browser (Unreal Pixel Streaming). No install, works on phones.
   Costs money per fan per hour, so the stream only runs while a fan is actually watching.

Both use the same packaged game; the Windows build is the one the streaming host runs.

## What's in this folder

| File | Runs on | What it does |
| --- | --- | --- |
| `build/enable_pixel_streaming.py` | Rob's Mac | Turns on the Pixel Streaming plugin in `MyProject2.uproject` (keeps a `.bak`, `--undo` restores) |
| `build/zip_project_mac.sh` | Rob's Mac | Zips the Unreal project (without rebuildable caches) to hand to the Windows PC |
| `build/package_mac.sh` | Rob's Mac | Packages the Mac app |
| `build/package_windows.ps1` | Windows PC (rented cloud PC is fine) | Packages the Windows game and zips it for the streaming host / Windows app |
| `web/watch.html` | Any web host | Standalone "Watch live" player (`?stream=<url>&artist=&show=`) |
| `web/tdz-distro/LiveShow.tsx` + `stageverseShows.ts` | TDZ Distribution (Lovable) | The `/live/:slug` page and the list of shows |
| `selfhost/start_stream.ps1` | Our own Windows GPU server (later) | Starts Epic's signalling server + the game for one stream |
| `tests/` | anywhere | `python3 -m pytest streaming/tests` |

## Why a Windows PC is needed

Rob's Mac (Intel, macOS 12, UE 5.3) can package the **Mac** app, but Unreal can only package
**Windows** games on Windows. Streaming hosts run Windows builds. Plan: rent a Windows cloud PC
with a GPU for a few hours (~$1/hour), install UE 5.3 from the Epic launcher, unzip the project,
run `package_windows.ps1`. Untested risk: any Fab pack or plugin that only exists on Rob's Mac
must be inside the project folder (or installed on the cloud PC too), or the build will miss it.

## Streaming host

| Route | Cost | Notes |
| --- | --- | --- |
| **Eagle 3D Streaming (start here)** | Core $29/month incl. 300 min, 10 fans at once; then $0.10/min (~$6 per fan-hour) | Upload the Windows zip, get an embed link, paste it into `stageverseShows.ts` |
| Own servers (AWS g4dn.xlarge) | ~$0.55 per fan-hour + our time | `selfhost/start_stream.ps1`; needs TURN, autoscaling, a matchmaker |
| Watch-only broadcast | one server shared by many fans via Epic's SFU | Fans see the broadcast camera cut, can't walk around; next step after the first stream works |

Cost guards built into both player pages: the stream starts only when the fan presses
"Enter the show"; it ends on "Leave show", after 3 minutes with the tab hidden, when
"Still watching?" (every 45 min) gets no answer in 60 s, and at the show's time limit.

## Order of steps (one at a time for Rob)

1. Mac: `python3 streaming/build/enable_pixel_streaming.py "$HOME/Documents/Unreal Projects/MyProject2"`, open Unreal once, check the stadium still loads.
2. Mac: `bash streaming/build/package_mac.sh` and double-click the app: first test of StageVerse as its own app.
3. Mac: `bash streaming/build/zip_project_mac.sh`, upload the zip somewhere the cloud PC can fetch it.
4. **Needs Rob's OK (money):** rent the Windows cloud PC, run `package_windows.ps1`.
5. **Needs Rob's OK (money):** Eagle 3D Streaming Core plan, upload the Windows zip, test the stream link.
6. **Needs Rob's OK (changes the live app):** add `LiveShow.tsx` + `stageverseShows.ts` to TDZ Distro,
   route `/live/:slug`, and a "Watch live" button on the artist page when `showForArtist(artistId)` returns a show.

## The app release (planned, not built yet)

- **Windows**: installer (Inno Setup) around the packaged build; code-signing certificate so Windows doesn't warn.
- **Mac**: Apple Developer account ($99/year) to sign and notarize the app, else macOS blocks it.
- **Where fans get it**: a download button in TDZ Distribution first; Epic Games Store (12% cut, no fee)
  and/or Steam ($100 per app, 30% cut) after.
- **TDZ login in the app**: the app opens the TDZ sign-in page in the browser, TDZ hands back a
  one-time code through a `stageverse://` link, and the app trades it for the fan's session and tickets.
- **Phones**: stream only for now (the app needs a gaming PC or Mac).
