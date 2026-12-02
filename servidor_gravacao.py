import datetime
import json
import os
import shutil
import subprocess
import threading
import urllib.parse
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAVE_DIR = os.path.join(BASE_DIR, "Gravacoes")
os.makedirs(SAVE_DIR, exist_ok=True)

FFMPEG_PATH = shutil.which("ffmpeg")

SESSIONS_LOCK = threading.Lock()
SESSIONS = {}


def safe_filename(name: str) -> str:
    base = os.path.basename(name or "Treinamento")
    return "".join(c for c in base if c.isalnum() or c in "._- ")


class RecorderServerHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        # Keep console clean; log only errors or key events manually
        pass

    def _send_json(self, status: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return b""
        remaining = length
        parts = []
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 1024 * 1024))
            if not chunk:
                break
            parts.append(chunk)
            remaining -= len(chunk)
        return b"".join(parts)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ("/", "/GravadorPro.html"):
            html_path = os.path.join(BASE_DIR, "GravadorPro.html")
            if not os.path.isfile(html_path):
                self.send_error(HTTPStatus.NOT_FOUND, "GravadorPro.html not found")
                return
            with open(html_path, "rb") as f:
                data = f.read()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "ffmpeg": bool(FFMPEG_PATH),
                    "saveDir": SAVE_DIR,
                },
            )
            return

        if path == "/api/recordings":
            items = []
            for fname in os.listdir(SAVE_DIR):
                if fname == "" or "_gravando." in fname or fname.startswith(("_upload_", "_seek_")):
                    continue
                if not fname.lower().endswith((".mp4", ".webm", ".mkv", ".mov")):
                    continue
                fpath = os.path.join(SAVE_DIR, fname)
                if os.path.isfile(fpath):
                    st = os.stat(fpath)
                    items.append(
                        {
                            "filename": fname,
                            "bytes": st.st_size,
                            "mtime": st.st_mtime,
                            "url": f"/api/session/file?name={urllib.parse.quote(fname)}",
                        }
                    )
            items.sort(key=lambda x: x["mtime"], reverse=True)
            self._send_json(HTTPStatus.OK, {"ok": True, "items": items})
            return

        if path == "/api/session/file":
            qs = urllib.parse.parse_qs(parsed.query)
            fname = safe_filename(qs.get("name", [""])[0])
            fpath = os.path.join(SAVE_DIR, fname)
            if not fname or not os.path.isfile(fpath):
                self.send_error(HTTPStatus.NOT_FOUND, "Arquivo nao encontrado")
                return
            size = os.path.getsize(fpath)
            ctype = "video/mp4" if fname.lower().endswith(".mp4") else "video/webm"
            range_hdr = self.headers.get("Range")
            if range_hdr and range_hdr.startswith("bytes="):
                spec = range_hdr.replace("bytes=", "").split(",")[0].strip()
                parts = spec.split("-")
                start = int(parts[0]) if parts[0] else 0
                end = int(parts[1]) if len(parts) > 1 and parts[1] else size - 1
                end = min(end, size - 1)
                if start >= size or start > end:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                length = end - start + 1
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length", str(length))
                self.end_headers()
                with open(fpath, "rb") as f:
                    f.seek(start)
                    rem = length
                    while rem > 0:
                        buf = f.read(min(rem, 1024 * 1024))
                        if not buf:
                            break
                        self.wfile.write(buf)
                        rem -= len(buf)
                return

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(size))
            if qs.get("download", ["0"])[0] == "1":
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.end_headers()
            with open(fpath, "rb") as f:
                while True:
                    buf = f.read(1024 * 1024)
                    if not buf:
                        break
                    self.wfile.write(buf)
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/api/session/start":
            raw_body = self._read_body()
            try:
                opts = json.loads(raw_body.decode("utf-8")) if raw_body else {}
            except Exception:
                opts = {}
            ext = "mp4" if opts.get("ext") == "mp4" else "webm"
            stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            final_name = f"Treinamento_{stamp}.{ext}"
            raw_name = f"Treinamento_{stamp}_gravando.{ext}"
            raw_path = os.path.join(SAVE_DIR, raw_name)
            final_path = os.path.join(SAVE_DIR, final_name)

            sid = uuid.uuid4().hex[:12]
            fh = open(raw_path, "wb")
            with SESSIONS_LOCK:
                SESSIONS[sid] = {
                    "id": sid,
                    "ext": ext,
                    "fh": fh,
                    "lock": threading.Lock(),
                    "raw_path": raw_path,
                    "final_path": final_path,
                    "final_name": final_name,
                    "bytes": 0,
                }
            print(f"[GRAVANDO] Sessao {sid} iniciada -> {raw_path}", flush=True)
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "sessionId": sid,
                    "filename": final_name,
                    "savePath": final_path,
                },
            )
            return

        if path == "/api/session/chunk":
            sid = qs.get("id", [""])[0]
            with SESSIONS_LOCK:
                sess = SESSIONS.get(sid)
            if not sess:
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Sessao invalida"})
                return
            data = self._read_body()
            if data:
                with sess["lock"]:
                    sess["fh"].write(data)
                    sess["fh"].flush()
                    sess["bytes"] += len(data)
            self._send_json(HTTPStatus.OK, {"ok": True, "bytes": sess["bytes"]})
            return

        if path == "/api/session/finish":
            sid = qs.get("id", [""])[0]
            with SESSIONS_LOCK:
                sess = SESSIONS.pop(sid, None)
            if not sess:
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Sessao nao encontrada"})
                return

            with sess["lock"]:
                sess["fh"].flush()
                sess["fh"].close()

            raw_path = sess["raw_path"]
            final_path = sess["final_path"]
            final_name = sess["final_name"]

            # Remux without re-encoding so timeline/duration metadata is valid even after 8+ hours
            if FFMPEG_PATH and os.path.isfile(raw_path) and os.path.getsize(raw_path) > 0:
                try:
                    cmd = [FFMPEG_PATH, "-y", "-i", raw_path, "-c", "copy"]
                    if sess["ext"] == "mp4":
                        cmd += ["-movflags", "+faststart"]
                    cmd.append(final_path)
                    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
                    if res.returncode == 0 and os.path.isfile(final_path) and os.path.getsize(final_path) > 0:
                        os.remove(raw_path)
                    else:
                        if os.path.isfile(final_path):
                            os.remove(final_path)
                        os.replace(raw_path, final_path)
                except Exception:
                    if os.path.isfile(raw_path) and not os.path.isfile(final_path):
                        os.replace(raw_path, final_path)
            else:
                if os.path.isfile(raw_path):
                    os.replace(raw_path, final_path)

            final_size = os.path.getsize(final_path) if os.path.isfile(final_path) else sess["bytes"]
            print(f"[CONCLUIDO] Salvo em {final_path} ({final_size / (1024*1024):.1f} MB)", flush=True)
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "filename": final_name,
                    "savePath": final_path,
                    "bytes": final_size,
                    "downloadUrl": f"/api/session/file?name={urllib.parse.quote(final_name)}",
                },
            )
            return

        if path == "/api/edit/upload":
            ext = safe_filename(qs.get("ext", ["mp4"])[0]).lstrip(".") or "mp4"
            if ext not in ("mp4", "webm", "mkv", "mov", "avi"):
                ext = "mp4"
            temp_name = f"_upload_{uuid.uuid4().hex[:10]}.{ext}"
            temp_path = os.path.join(SAVE_DIR, temp_name)
            length = int(self.headers.get("Content-Length", "0"))
            rem = length
            with open(temp_path, "wb") as f:
                while rem > 0:
                    buf = self.rfile.read(min(rem, 1024 * 1024))
                    if not buf:
                        break
                    f.write(buf)
                    rem -= len(buf)
            self._send_json(HTTPStatus.OK, {"ok": True, "tempName": temp_name})
            return

        if path == "/api/edit/fix-seek":
            if not FFMPEG_PATH:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "FFmpeg nao encontrado"})
                return
            raw_body = self._read_body()
            try:
                opts = json.loads(raw_body.decode("utf-8"))
            except Exception:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "JSON invalido"})
                return

            src_name = safe_filename(opts.get("sourceName") or opts.get("tempName") or "")
            is_temp = bool(opts.get("tempName")) or src_name.startswith(("_upload_", "_seek_"))
            src_path = os.path.join(SAVE_DIR, src_name)
            if not src_name or not os.path.isfile(src_path):
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Video de origem nao encontrado"})
                return

            ext = os.path.splitext(src_name)[1].lower().lstrip(".") or "webm"
            if ext not in ("webm", "mp4", "mkv", "mov"):
                ext = "webm"
            fixed_name = f"_seek_{uuid.uuid4().hex[:10]}.{ext}"
            fixed_path = os.path.join(SAVE_DIR, fixed_name)

            cmd = [FFMPEG_PATH, "-y", "-i", src_path, "-c", "copy"]
            if ext == "mp4":
                cmd += ["-movflags", "+faststart"]
            cmd.append(fixed_path)

            try:
                res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=300)
                if res.returncode != 0 or not os.path.isfile(fixed_path) or os.path.getsize(fixed_path) == 0:
                    err_tail = res.stderr.decode("utf-8", errors="ignore")[-300:]
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": err_tail})
                    return
                if is_temp and os.path.isfile(src_path):
                    try:
                        os.remove(src_path)
                    except Exception:
                        pass
                fixed_size = os.path.getsize(fixed_path)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "fixedName": fixed_name,
                        "bytes": fixed_size,
                        "url": f"/api/session/file?name={urllib.parse.quote(fixed_name)}",
                    },
                )
            except Exception as ex:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(ex)})
            return

        if path == "/api/edit/process":
            if not FFMPEG_PATH:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "FFmpeg nao encontrado"})
                return
            raw_body = self._read_body()
            try:
                opts = json.loads(raw_body.decode("utf-8"))
            except Exception:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "JSON invalido"})
                return

            src_name = safe_filename(opts.get("sourceName") or opts.get("tempName") or "")
            is_temp = bool(opts.get("tempName")) or src_name.startswith(("_upload_", "_seek_"))
            src_path = os.path.join(SAVE_DIR, src_name)
            if not src_name or not os.path.isfile(src_path):
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Video de origem nao encontrado"})
                return

            start_sec = max(0.0, float(opts.get("startSec", 0) or 0))
            end_sec = float(opts.get("endSec", 0) or 0)
            duration = max(0.2, end_sec - start_sec) if end_sec > start_sec else None

            crop = opts.get("crop")
            vf_filters = []
            if isinstance(crop, dict) and crop.get("w") and crop.get("h"):
                cx = max(0, int(crop["x"]))
                cy = max(0, int(crop["y"]))
                cw = max(2, (int(crop["w"]) // 2) * 2)
                ch = max(2, (int(crop["h"]) // 2) * 2)
                vf_filters.append(f"crop={cw}:{ch}:{cx}:{cy}")
            else:
                vf_filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")

            stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            uid = uuid.uuid4().hex[:4]
            base_label = safe_filename(os.path.splitext(opts.get("label") or "")[0]).strip()
            prefix = f"Recorte_{base_label}_" if base_label else "Recorte_"
            out_name = f"{prefix}{stamp}_{uid}.mp4"
            out_path = os.path.join(SAVE_DIR, out_name)

            cmd = [FFMPEG_PATH, "-y"]
            if start_sec > 0:
                cmd += ["-ss", f"{start_sec:.3f}"]
            cmd += ["-i", src_path]
            if duration is not None:
                cmd += ["-t", f"{duration:.3f}"]
            cmd += [
                "-vf",
                ",".join(vf_filters),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                out_path,
            ]

            print(f"[RECORTE] Processando {src_name} -> {out_name}", flush=True)
            try:
                res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=1800)
                if is_temp and os.path.isfile(src_path):
                    try:
                        os.remove(src_path)
                    except Exception:
                        pass
                if res.returncode != 0 or not os.path.isfile(out_path):
                    err_tail = res.stderr.decode("utf-8", errors="ignore")[-400:]
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": f"Erro FFmpeg: {err_tail}"})
                    return
                out_size = os.path.getsize(out_path)
                print(f"[RECORTE PRONTO] {out_path} ({out_size / (1024*1024):.1f} MB)", flush=True)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "filename": out_name,
                        "savePath": out_path,
                        "bytes": out_size,
                        "downloadUrl": f"/api/session/file?name={urllib.parse.quote(out_name)}",
                    },
                )
            except Exception as ex:
                if is_temp and os.path.isfile(src_path):
                    try:
                        os.remove(src_path)
                    except Exception:
                        pass
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(ex)})
            return

        self.send_error(HTTPStatus.NOT_FOUND)


def cleanup_temp_files():
    for fname in os.listdir(SAVE_DIR):
        if fname.startswith(("_upload_", "_seek_")):
            try:
                os.remove(os.path.join(SAVE_DIR, fname))
            except Exception:
                pass


def main():
    cleanup_temp_files()
    port = 8765
    server = ThreadingHTTPServer(("127.0.0.1", port), RecorderServerHandler)
    print("============================================================", flush=True)
    print("  GravadorPro - Modo Dia Inteiro (Gravacao Direta no Disco)", flush=True)
    print("============================================================", flush=True)
    print(f"  Pasta das gravacoes: {SAVE_DIR}", flush=True)
    print(f"  Acesse: http://127.0.0.1:{port}/GravadorPro.html", flush=True)
    print("  Nao feche esta janela enquanto estiver gravando!", flush=True)
    print("============================================================", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        with SESSIONS_LOCK:
            for sess in SESSIONS.values():
                try:
                    sess["fh"].flush()
                    sess["fh"].close()
                except Exception:
                    pass
        server.server_close()


if __name__ == "__main__":
    main()
