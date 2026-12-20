import os, shutil, tempfile, glob
from flask import Flask, request, jsonify, send_file, send_from_directory
import yt_dlp

app = Flask(__name__, static_folder="static")

def valid(url):
    return isinstance(url, str) and url.startswith(("http://", "https://"))

@app.get("/")
def home():
    return send_from_directory("static", "index.html")

@app.post("/api/info")
def info():
    url = (request.get_json(silent=True) or {}).get("url", "").strip()
    if not valid(url):
        return jsonify(error="That doesn't look like a link. Paste a full URL starting with http."), 400
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "noplaylist": True}) as ydl:
            d = ydl.extract_info(url, download=False)
    except Exception:
        return jsonify(error="Couldn't read that link. Check the URL, or the site may not be supported."), 422
    heights = sorted({f["height"] for f in d.get("formats", [])
                      if f.get("height") and f.get("vcodec") != "none"}, reverse=True)
    return jsonify(title=d.get("title", "Untitled"), thumbnail=d.get("thumbnail"),
                   duration=d.get("duration"), uploader=d.get("uploader"), heights=heights[:6])

@app.get("/api/download")
def download():
    url = request.args.get("url", "")
    kind = request.args.get("kind", "mp4")
    height = int(request.args.get("height", 1080) or 1080)
    if not valid(url):
        return "Invalid URL", 400
    tmp = tempfile.mkdtemp()
    opts = {"quiet": True, "noplaylist": True, "outtmpl": os.path.join(tmp, "%(title).80s.%(ext)s")}
    if kind == "mp3":
        opts.update(format="bestaudio/best", postprocessors=[
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}])
    else:
        opts.update(format=f"bestvideo[height<={height}]+bestaudio/best[height<={height}]/best",
                    merge_output_format="mp4")
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        path = glob.glob(os.path.join(tmp, "*"))[0]
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        return "Download failed. Try another quality.", 500
    resp = send_file(path, as_attachment=True, download_name=os.path.basename(path))
    resp.call_on_close(lambda: shutil.rmtree(tmp, ignore_errors=True))
    return resp

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
