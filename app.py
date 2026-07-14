import os
import uuid
from flask import Flask, request, jsonify, render_template, Response
import yt_dlp

app = Flask(__name__)
DOWNLOAD_DIR = "/tmp/downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/download", methods=["POST"])
def download():
    data = request.json or {}
    url = data.get("url")
    fmt = data.get("format", "mp4")                     # mp3 / wav / mp4
    audio_quality = data.get("audio_quality", "192")     # 128/192/256/320
    video_quality = data.get("video_quality", "best")    # 360/480/720/1080/1440/2160/best

    if not url:
        return jsonify({"error": "Brak linku"}), 400

    job_id = str(uuid.uuid4())
    outtmpl = os.path.join(DOWNLOAD_DIR, f"{job_id}.%(ext)s")
    
    # Bazowe opcje yt-dlp
    ydl_opts = {
        "outtmpl": outtmpl,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True
    }

    # Konfiguracja formatu i jakości
    if fmt in ("mp3", "wav"):
        ydl_opts["format"] = "bestaudio/best"
        pp = {"key": "FFmpegExtractAudio", "preferredcodec": fmt}
        if fmt == "mp3":
            pp["preferredquality"] = audio_quality
        ydl_opts["postprocessors"] = [pp]
    else:
        # Obsługa wideo + dokończenie uciętej logiki
        if video_quality == "best":
            ydl_opts["format"] = "bestvideo+bestaudio/best"
        else:
            h = video_quality.replace("p", "")  # Usuwamy "p" np. "1080p" -> "1080"
            ydl_opts["format"] = f"bestvideo[height<={h}]+bestaudio/best"

    try:
        # Pobieranie pliku na serwer
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        # Znajdujemy plik, który faktycznie powstał (ze względu na dynamiczne rozszerzenia)
        downloaded_files = [f for f in os.listdir(DOWNLOAD_DIR) if f.startswith(job_id)]
        if not downloaded_files:
            return jsonify({"error": "Błąd serwera: Plik nie został utworzony"}), 500

        actual_file_name = downloaded_files[0]
        file_path = os.path.join(DOWNLOAD_DIR, actual_file_name)

        # Bezpieczne strumieniowanie pliku do klienta i usuwanie go z dysku PO zakończeniu transferu
        def generate_and_cleanup():
            with open(file_path, "rb") as f:
                yield from f
            try:
                os.remove(file_path)
            except Exception as e:
                app.logger.error(f"Nie udało się usunąć pliku tymczasowego: {e}")

        # Zwracamy odpowiedź jako strumień binarny
        response = Response(generate_and_cleanup(), mimetype="application/octet-stream")
        response.headers["Content-Disposition"] = f'attachment; filename="{actual_file_name}"'
        return response

    except Exception as e:
        # W razie błędu próbujemy usunąć ewentualne pliki tymczasowe dla tego job_id
        for f in os.listdir(DOWNLOAD_DIR):
            if f.startswith(job_id):
                try:
                    os.remove(os.path.join(DOWNLOAD_DIR, f))
                except:
                    pass
        return jsonify({"error": f"Błąd pobierania: {str(e)}"}), 500

if __name__ == "__main__":
    # Uruchomienie z obsługą wielu wątków (threaded=True zapobiega blokowaniu serwera)
    app.run(debug=True, threaded=True)