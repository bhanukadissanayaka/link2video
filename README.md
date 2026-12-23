# Link2Video

Save a video or its audio to your Windows computer from a link. Works with public YouTube, Instagram, TikTok and Facebook links.

Link2Video has two parts:

- **The Microsoft Edge extension**, where you paste the link. Its source is in [`extension`](extension).
- **The Windows helper**, a small program that does the download on your own computer. No download goes through a Link2Video server. Its source is in [`windows-helper`](windows-helper).

## Features

- Video (480p, 720p, 1080p, 1440p or 4K preferred) or MP3
- Percent, speed, size and time left while downloading
- A list of recent downloads, kept only in your browser
- The downloader checks for updates once a day and updates itself

## Install

Windows only. You need an internet connection.

1. Install [Link2Video from the Edge Add-ons store](https://microsoftedge.microsoft.com/addons/detail/link2video-local-download/dmdkaclllaccjjakmoekdfmagjllcpad).
2. Download the `Link2Video-Windows-Helper` ZIP from the [latest release](https://github.com/bhanukadissanayaka/link2video/releases/latest), under **Assets**.
3. Right-click the ZIP, choose **Extract All**, and open the extracted folder.
4. Run `SETUP.cmd` and wait for **Setup complete**. It installs Python, FFmpeg and Deno if they are missing.
5. Restart Edge, open Link2Video and click **Check connection**.

To update the helper, repeat steps 2 to 5 with the new ZIP.

## Use

1. Click the Link2Video button in Edge, or paste a video link into the page.
2. Choose video or MP3, and the quality.
3. Click **Download to computer** and keep the tab open until it finishes.

Files are saved in `Downloads\Link2Video`.

## If something goes wrong

| Problem | What to do |
|---|---|
| "Unexpected output path" | Install helper 1.0.6 or later. |
| Downloads suddenly stop working | Run `UPDATE.cmd`, then try again. |
| The helper is not connected | Run `SETUP.cmd` again and restart Edge. |
| `winget` is missing | Install or update **App Installer** from the Microsoft Store, then run `SETUP.cmd` again. |
| A video is unavailable | Private, protected or login-only videos cannot be downloaded. |

To remove the helper, close Edge and run `UNINSTALL.cmd`. Your downloaded files are kept.

## Permission and privacy

Only save videos that you own or have permission to save, and follow the rules of the site they come from.

See the [privacy policy](PRIVACY.md). Downloads use [yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org) and [Deno](https://deno.com).
