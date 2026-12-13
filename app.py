import os
import random
import re
import hashlib
import secrets
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from flask import Flask, Response, jsonify, request, send_from_directory
import requests

app = Flask(__name__, static_folder="static")
app.logger.setLevel("INFO")
IMMICH_URL = os.environ.get("IMMICH_URL", "").rstrip("/")
IMMICH_API_KEY = os.environ.get("IMMICH_API_KEY", "")
SLIDE_SECONDS = max(5, int(os.environ.get("SLIDE_SECONDS", "30")))
TZ = os.environ.get("TZ", "Europe/Rome")
DISPLAY_LANGUAGE = os.environ.get("DISPLAY_LANGUAGE", "en").strip().lower()
if DISPLAY_LANGUAGE not in ("en", "it"):
    DISPLAY_LANGUAGE = "en"
WEATHER_API_KEY = os.environ.get("WEATHER_API_KEY", "")
WEATHER_LAT = os.environ.get("WEATHER_LAT", "")
WEATHER_LON = os.environ.get("WEATHER_LON", "")
INCLUDE_ALBUM_IDS = [value.strip() for value in os.environ.get("INCLUDE_ALBUM_IDS", "").split(",") if value.strip()]
EXCLUDE_ALBUM_IDS = [value.strip() for value in os.environ.get("EXCLUDE_ALBUM_IDS", "").split(",") if value.strip()]
NAVIDROME_URL = os.environ.get("NAVIDROME_URL", "").rstrip("/")
NAVIDROME_USER = os.environ.get("NAVIDROME_USER", "")
NAVIDROME_PASSWORD = os.environ.get("NAVIDROME_PASSWORD", "")
MUSIC_ENABLED = os.environ.get("ENABLE_MUSIC", "true").strip().lower() in ("1", "true", "yes", "on")
weather_cache = {"at": 0, "value": None, "icon": None}
music_errors = {}


def display_text(english, italian):
    return italian if DISPLAY_LANGUAGE == "it" else english


def navidrome_auth_params():
    salt = secrets.token_hex(8)
    token = hashlib.md5((NAVIDROME_PASSWORD + salt).encode("utf-8")).hexdigest()
    return {"u": NAVIDROME_USER, "t": token, "s": salt, "v": "1.16.1", "c": "ImmichLiteFrame", "f": "json"}


def navidrome_api_url(endpoint):
    return NAVIDROME_URL + "/rest/" + endpoint + ".view"


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/api/config")
def config():
    return jsonify({"slideSeconds": SLIDE_SECONDS, "displayLanguage": DISPLAY_LANGUAGE, "musicEnabled": bool(MUSIC_ENABLED and NAVIDROME_URL and NAVIDROME_USER and NAVIDROME_PASSWORD)})


@app.get("/api/music/playlist")
def music_playlist():
    if not (MUSIC_ENABLED and NAVIDROME_URL and NAVIDROME_USER and NAVIDROME_PASSWORD):
        return jsonify({"enabled": False, "songs": []})
    try:
        params = navidrome_auth_params()
        params["size"] = 50
        response = requests.get(navidrome_api_url("getRandomSongs"), params=params, timeout=30)
        response.raise_for_status()
        payload = response.json().get("subsonic-response", {})
        if payload.get("status") != "ok":
            message = (payload.get("error") or {}).get("message", "Invalid Navidrome response")
            raise ValueError(message)
        songs = (payload.get("randomSongs") or {}).get("song", [])
        if isinstance(songs, dict):
            songs = [songs]
        return jsonify({"enabled": True, "songs": [
            {"id": song.get("id"), "title": song.get("title", ""),
             "artist": song.get("artist", ""), "album": song.get("album", ""),
             "coverArt": song.get("coverArt", ""), "duration": song.get("duration", 0)}
            for song in songs if song.get("id")
        ]})
    except (requests.RequestException, ValueError, TypeError) as exc:
        app.logger.warning("Navidrome playlist request failed: %s", exc)
        return jsonify({"enabled": True, "songs": [], "error": display_text("Could not read the Navidrome library", "Impossibile leggere la libreria Navidrome")}), 502


@app.get("/music/cover/<cover_id>")
def music_cover(cover_id):
    if not (MUSIC_ENABLED and NAVIDROME_URL and NAVIDROME_USER and NAVIDROME_PASSWORD):
        return display_text("Navidrome is not configured", "Navidrome non configurato"), 503
    if not re.fullmatch(r"[A-Za-z0-9._-]+", cover_id):
        return display_text("Invalid cover ID", "ID copertina non valido"), 400
    params = navidrome_auth_params()
    params.pop("f", None)
    params.update({"id": cover_id, "size": 240})
    try:
        upstream = requests.get(navidrome_api_url("getCoverArt"), params=params, stream=True, timeout=(15, 30))
        if upstream.status_code >= 400:
            upstream.close()
            return display_text("Cover unavailable", "Copertina non disponibile"), upstream.status_code

        def cover_chunks():
            try:
                for chunk in upstream.iter_content(32 * 1024):
                    if chunk:
                        yield chunk
            finally:
                upstream.close()

        result = Response(cover_chunks(), content_type=upstream.headers.get("Content-Type", "image/jpeg"), direct_passthrough=True)
        result.headers["Cache-Control"] = "public, max-age=86400"
        return result
    except requests.RequestException:
        app.logger.warning("Navidrome cover request failed for %s", cover_id)
        return display_text("Could not retrieve cover", "Errore nel recupero della copertina"), 502


@app.get("/music/stream/<song_id>")
def music_stream(song_id):
    if not (MUSIC_ENABLED and NAVIDROME_URL and NAVIDROME_USER and NAVIDROME_PASSWORD):
        return display_text("Navidrome is not configured", "Navidrome non configurato"), 503
    if not re.fullmatch(r"[A-Za-z0-9._-]+", song_id):
        return display_text("Invalid track ID", "ID brano non valido"), 400
    params = navidrome_auth_params()
    params.pop("f", None)
    params.update({"id": song_id, "format": "mp3"})
    headers = {}
    if request.headers.get("Range"):
        headers["Range"] = request.headers["Range"]
    try:
        app.logger.info("Requesting Navidrome stream for track %s", song_id)
        upstream = requests.get(navidrome_api_url("stream"), params=params, headers=headers, stream=True, timeout=(15, 60))
        content_type = upstream.headers.get("Content-Type", "")
        app.logger.info("Navidrome stream response: status=%s content_type=%s", upstream.status_code, content_type or "missing")
        if upstream.status_code >= 400 or not (content_type.startswith("audio/") or "octet-stream" in content_type):
            body = upstream.raw.read(4096).decode("utf-8", "replace")
            error_message = display_text("Navidrome returned a non-audio response ({})", "Navidrome ha restituito una risposta non audio ({})").format(content_type or display_text("unknown type", "tipo sconosciuto"))
            try:
                parsed = json.loads(body)
                error_message = (parsed.get("subsonic-response", {}).get("error") or {}).get("message", error_message)
            except (ValueError, AttributeError):
                match = re.search(r'message="([^"]+)"', body)
                if match:
                    error_message = match.group(1)
            music_errors[song_id] = error_message[:240]
            upstream.close()
            return "Navidrome stream error", upstream.status_code if upstream.status_code >= 400 else 502

        def stream_chunks():
            try:
                for chunk in upstream.iter_content(64 * 1024):
                    if chunk:
                        yield chunk
                app.logger.info("Navidrome stream completed for track %s", song_id)
            finally:
                upstream.close()

        result = Response(stream_chunks(), status=upstream.status_code, content_type=upstream.headers.get("Content-Type", "audio/mpeg"), direct_passthrough=True)
        for header in ("Content-Length", "Content-Range", "Accept-Ranges"):
            if upstream.headers.get(header):
                result.headers[header] = upstream.headers[header]
        return result
    except requests.RequestException:
        app.logger.exception("Navidrome stream request failed")
        music_errors[song_id] = display_text("The container cannot reach Navidrome for the audio stream", "Il container non riesce a contattare Navidrome per lo stream")
        return display_text("Navidrome streaming error", "Errore nello streaming Navidrome"), 502


@app.get("/api/music/error/<song_id>")
def music_stream_error(song_id):
    return jsonify({"error": music_errors.pop(song_id, display_text("The browser cannot decode or play this audio format", "Il browser non riesce a decodificare o riprodurre questo formato audio"))})


@app.get("/api/status")
def status_info():
    now = datetime.now(ZoneInfo(TZ))
    weekdays = {
        "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "it": ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"],
    }
    date_format = "%d/%m/%Y" if DISPLAY_LANGUAGE == "it" else "%m/%d/%Y"
    result = {"time": now.strftime("%H:%M"), "date": now.strftime(date_format), "weekday": weekdays[DISPLAY_LANGUAGE][now.weekday()], "weather": None, "weatherIcon": None}
    if WEATHER_API_KEY and WEATHER_LAT and WEATHER_LON:
        if weather_cache["value"] is None or now.timestamp() - weather_cache["at"] > 1800:
            try:
                response = requests.get(
                    "https://api.openweathermap.org/data/2.5/weather",
                    params={"lat": WEATHER_LAT, "lon": WEATHER_LON, "appid": WEATHER_API_KEY, "units": "metric", "lang": DISPLAY_LANGUAGE},
                    timeout=12,
                )
                response.raise_for_status()
                data = response.json()
                conditions = data.get("weather", [{}])[0]
                temperature = data.get("main", {}).get("temp")
                if temperature is not None:
                    weather_cache["value"] = "{}°C".format(round(temperature))
                    weather_cache["icon"] = conditions.get("icon")
                    weather_cache["at"] = now.timestamp()
            except (requests.RequestException, ValueError, IndexError):
                app.logger.warning("Could not refresh weather data")
        result["weather"] = weather_cache["value"]
        result["weatherIcon"] = weather_cache["icon"]
    return jsonify(result)


@app.get("/weather-icon/<icon_code>")
def weather_icon(icon_code):
    if not re.fullmatch(r"[0-9]{2}[dn]", icon_code):
        return display_text("Invalid weather icon", "Icona non valida"), 404
    try:
        response = requests.get("https://openweathermap.org/img/wn/{}@2x.png".format(icon_code), timeout=12)
        response.raise_for_status()
        result = Response(response.content, content_type="image/png")
        result.headers["Cache-Control"] = "public, max-age=86400"
        return result
    except requests.RequestException:
        app.logger.warning("Could not load weather icon %s", icon_code)
        return display_text("Weather icon unavailable", "Icona meteo non disponibile"), 502


@app.get("/api/photos")
def photos():
    if not IMMICH_URL or not IMMICH_API_KEY:
        return jsonify({"error": display_text("Set IMMICH_URL and IMMICH_API_KEY in the .env file", "Configura IMMICH_URL e IMMICH_API_KEY nel file .env")}), 503
    headers = {"x-api-key": IMMICH_API_KEY, "Content-Type": "application/json"}
    try:
        # Ask Immich for a random sample across the whole library, not just
        # the newest page. Try the v3 filter shape, then the legacy shape.
        search_filter = {"type": {"eq": "IMAGE"}}
        if INCLUDE_ALBUM_IDS:
            search_filter["albumIds"] = {"any": INCLUDE_ALBUM_IDS}
        if EXCLUDE_ALBUM_IDS:
            search_filter["albumIds"] = dict(search_filter.get("albumIds", {}), none=EXCLUDE_ALBUM_IDS)
        response = requests.post(
            IMMICH_URL + "/api/search/random",
            headers=headers,
            json={"size": 100, "withExif": True, "filter": search_filter},
            timeout=30,
        )
        if response.status_code >= 400:
            if EXCLUDE_ALBUM_IDS:
                response.raise_for_status()
            response = requests.post(
                IMMICH_URL + "/api/search/random",
                headers=headers,
                json={"size": 100, "withExif": True, "type": "IMAGE", **({"albumIds": INCLUDE_ALBUM_IDS} if INCLUDE_ALBUM_IDS else {})},
                timeout=30,
            )
        if response.status_code >= 400:
            # Last-resort fallback for unusually old Immich installations.
            response = requests.post(
                IMMICH_URL + "/api/search/metadata",
                headers=headers,
                json={"type": "IMAGE", "size": 100, "page": 1, "withExif": True, **({"albumIds": INCLUDE_ALBUM_IDS} if INCLUDE_ALBUM_IDS else {})},
                timeout=30,
            )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, list):
            assets = data
        else:
            assets = data.get("assets", {}).get("items", [])
            if not assets and isinstance(data.get("assets"), list):
                assets = data["assets"]
        items = []
        for asset in assets:
            asset_id = asset.get("id")
            if not asset_id:
                continue
            exif = asset.get("exifInfo") or {}
            taken = exif.get("dateTimeOriginal") or asset.get("localDateTime") or asset.get("fileCreatedAt")
            date_label = ""
            if taken:
                date_label = str(taken)[:10]
                try:
                    from datetime import datetime
                    photo_date_format = "%d/%m/%Y" if DISPLAY_LANGUAGE == "it" else "%m/%d/%Y"
                    date_label = datetime.strptime(date_label, "%Y-%m-%d").strftime(photo_date_format)
                except ValueError:
                    pass
            place = ", ".join([part for part in [exif.get("city"), exif.get("state"), exif.get("country")] if part])
            items.append({"id": asset_id, "date": date_label, "place": place})
        random.shuffle(items)
        return jsonify({"items": items})
    except (requests.RequestException, ValueError) as exc:
        app.logger.exception("Immich request failed")
        return jsonify({"error": display_text("Could not connect to Immich: ", "Errore nel collegamento a Immich: ") + str(exc)}), 502


@app.get("/api/photo-info/<asset_id>")
def photo_info(asset_id):
    if not IMMICH_URL or not IMMICH_API_KEY:
        return jsonify({"albums": []}), 503
    try:
        response = requests.get(
            IMMICH_URL + "/api/albums",
            headers={"x-api-key": IMMICH_API_KEY},
            params={"assetId": asset_id},
            timeout=20,
        )
        response.raise_for_status()
        data = response.json()
        albums = data if isinstance(data, list) else data.get("items", [])
        return jsonify({"albums": [album.get("albumName") or album.get("name") for album in albums if album.get("albumName") or album.get("name")]})
    except (requests.RequestException, ValueError):
        # Album labels are optional; keep the slideshow running when this API is unavailable.
        app.logger.warning("Could not load albums for asset %s", asset_id)
        return jsonify({"albums": []})


@app.get("/photo/<asset_id>")
def photo(asset_id):
    if not IMMICH_URL or not IMMICH_API_KEY:
        return display_text("Immich is not configured", "Immich non configurato"), 503
    try:
        upstream = requests.get(
            IMMICH_URL + "/api/assets/" + asset_id + "/thumbnail",
            headers={"x-api-key": IMMICH_API_KEY},
            params={"size": "preview"},
            stream=True,
            timeout=60,
        )
        upstream.raise_for_status()
        return Response(upstream.iter_content(64 * 1024), content_type=upstream.headers.get("Content-Type", "image/jpeg"))
    except requests.RequestException:
        app.logger.exception("Thumbnail request failed")
        return display_text("Could not load photo", "Impossibile caricare la foto"), 502


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
