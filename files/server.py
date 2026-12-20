import glob
import ipaddress
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp
from flask import Flask, jsonify, request, send_file, send_from_directory
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address


BASE_DIR = Path(__file__).resolve().parent
app = Flask(
    __name__,
    static_folder=str(BASE_DIR / "static"),
    static_url_path="/static",
)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024

def client_ip():
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        return forwarded_for.split(",", 1)[0].strip()
    return get_remote_address()


limiter = Limiter(
    key_func=client_ip,
    app=app,
    default_limits=["60 per hour"],
    storage_uri=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
)

MAX_FILE_SIZE = 300 * 1024 * 1024
MAX_DURATION = 30 * 60
SUPPORTED_HEIGHTS = (360, 480, 720, 1080)
ALLOWED_DOMAINS = frozenset(
    {
        "youtube.com",
        "youtu.be",
    }
)


def valid_url(url):
    if not isinstance(url, str) or not url.strip() or len(url) > 2048:
        return False

    try:
        parsed = urlparse(url.strip())
        host = (parsed.hostname or "").lower().rstrip(".")

        if parsed.scheme.lower() != "https" or not host:
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        if parsed.port not in (None, 443):
            return False
        if not any(host == domain or host.endswith("." + domain) for domain in ALLOWED_DOMAINS):
            return False

        try:
            address = ipaddress.ip_address(host)
            if not address.is_global:
                return False
        except ValueError:
            pass

        return True
    except (TypeError, ValueError):
        return False


def cleanup(folder):
    shutil.rmtree(folder, ignore_errors=True)


def ydl_base_options():
    return {
        "quiet": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 2,
        "fragment_retries": 2,
        # Use Deno on Render and fall back to Node.js on a local Windows install.
        "js_runtimes": {"deno": {}, "node": {}},
    }


def safe_error_text(error):
    # Do not write complete video URLs (including private or unlisted IDs) to logs.
    message = re.sub(r"https?://[^\s\"'<>]+", "[video URL]", str(error))
    return message[:300]


def video_duration_filter(info, *, incomplete):
    duration = info.get("duration")
    if duration and duration > MAX_DURATION:
        return "Videos longer than 30 minutes are not supported."
    return None


@app.get("/")
def home():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/health")
def health():
    return jsonify(status="ok")


@app.post("/api/info")
@limiter.limit("20 per minute")
def info():
    data = request.get_json(silent=True)
    url = data.get("url") if isinstance(data, dict) else None

    if not valid_url(url):
        return jsonify(error="Please enter a valid HTTPS YouTube URL."), 400

    try:
        options = ydl_base_options()

        with yt_dlp.YoutubeDL(options) as ydl:
            details = ydl.extract_info(url.strip(), download=False)

        duration = details.get("duration")
        if duration and duration > MAX_DURATION:
            return jsonify(error="Videos longer than 30 minutes are not supported."), 400

        heights = sorted(
            {
                form.get("height")
                for form in details.get("formats", [])
                if form.get("height") in SUPPORTED_HEIGHTS
                and form.get("vcodec") != "none"
            },
            reverse=True,
        )

        return jsonify(
            title=details.get("title") or "Untitled",
            thumbnail=details.get("thumbnail"),
            duration=duration,
            uploader=details.get("uploader"),
            heights=heights,
        )
    except Exception as error:
        app.logger.warning(
            "Video information lookup failed (%s): %s",
            type(error).__name__,
            safe_error_text(error),
        )
        return jsonify(
            error="Unable to read this video. It may be unavailable or temporarily rate-limited."
        ), 422


@app.get("/api/download")
@limiter.limit("3 per hour")
def download():
    url = request.args.get("url", "").strip()
    kind = request.args.get("kind", "mp4")

    if not valid_url(url):
        return "Invalid or unsupported YouTube URL.", 400
    if kind not in ("mp4", "mp3"):
        return "Unsupported download format.", 400

    height = None
    if kind == "mp4":
        try:
            height = int(request.args.get("height", 1080))
        except (ValueError, TypeError):
            return "Invalid video quality.", 400
        if height not in SUPPORTED_HEIGHTS:
            return "Unsupported video quality.", 400

    temp_dir = tempfile.mkdtemp(prefix="clipsave_")
    options = ydl_base_options()
    options.update(
        {
            "outtmpl": os.path.join(temp_dir, "%(title).80s.%(ext)s"),
            "max_filesize": MAX_FILE_SIZE,
            "match_filter": video_duration_filter,
        }
    )

    if kind == "mp3":
        options.update(
            {
                "format": "bestaudio/best",
                "postprocessors": [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "192",
                    }
                ],
            }
        )
        expected_extension = ".mp3"
    else:
        options.update(
            {
                "format": (
                    f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                    f"best[height<={height}][ext=mp4]/"
                    f"bestvideo[height<={height}]+bestaudio/"
                    f"best[height<={height}]"
                ),
                "merge_output_format": "mp4",
                "remux_video": "mp4",
            }
        )
        expected_extension = ".mp4"

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.extract_info(url, download=True)

        files = [
            path
            for path in glob.glob(os.path.join(temp_dir, "*"))
            if os.path.isfile(path)
            and path.lower().endswith(expected_extension)
            and not path.endswith((".part", ".ytdl"))
        ]
        if not files:
            raise RuntimeError("yt-dlp did not create the requested output file.")

        path = max(files, key=os.path.getsize)
        if os.path.getsize(path) > MAX_FILE_SIZE:
            raise RuntimeError("The output file exceeded the size limit.")

        response = send_file(
            path,
            as_attachment=True,
            download_name=os.path.basename(path),
        )
        response.call_on_close(lambda: cleanup(temp_dir))
        return response
    except Exception as error:
        cleanup(temp_dir)
        app.logger.warning(
            "Video download failed (%s): %s",
            type(error).__name__,
            safe_error_text(error),
        )
        return (
            "Download failed. The video may be unavailable or temporarily rate-limited. "
            "Please wait a while before trying again.",
            502,
        )


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
    )
