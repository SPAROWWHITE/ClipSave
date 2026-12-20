# ClipSave

ClipSave is a small Flask app for saving public YouTube videos as MP4 or MP3. It supports regular YouTube links and Shorts. Use it only for videos you own or have permission to download, and follow YouTube's terms and applicable copyright law.

## Run locally on Windows

1. Install Python 3.11 or newer and FFmpeg.
2. Open this folder in VS Code and create a virtual environment if desired.
3. Install the packages:

   ```powershell
   py -3.11 -m pip install -r requirements.txt
   ```

4. Start the server:

   ```powershell
   py -3.11 server.py
   ```

5. Open <http://127.0.0.1:5000>.

The Windows install of Node.js can be used by yt-dlp for YouTube's JavaScript challenge checks. The Render container installs Deno and FFmpeg from the Dockerfile.

## Deploy to Render

Connect the repository to Render and create a **Web Service** with these settings:

- Runtime: Docker
- Branch: `main`
- Root directory: `files` (the repository contains this project in that folder)
- Region: Singapore, if available
- Instance: Free

The Dockerfile installs FFmpeg and Deno, then starts Gunicorn on Render's `PORT`. The free service may sleep after 15 minutes without traffic and can take about a minute to wake. Its local files are temporary; ClipSave does not keep downloaded files after serving them.

## Limits

- YouTube domains only
- MP4 resolutions: up to 1080p
- MP3 audio: 192 kbps
- Maximum video length: 30 minutes
- Maximum output size: 300 MB
- Basic in-memory rate limits; they reset when the service restarts

YouTube can temporarily rate-limit or block extraction requests. The JavaScript runtime helps with YouTube's challenge checks, but it cannot guarantee that a particular video will be downloadable.
