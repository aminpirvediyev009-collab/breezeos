from flask import Flask, request, jsonify
import subprocess
import os

app = Flask(__name__)

ENV = os.environ.copy()
ENV["LANG"] = "en_US.UTF-8"
ENV["LC_ALL"] = "en_US.UTF-8"

BASE_DIR = os.path.expanduser("~")

def safe_path(rel_path: str) -> str:
    clean = (rel_path or "").lstrip("/")
    full = os.path.abspath(os.path.join(BASE_DIR, clean))
    if not full.startswith(os.path.abspath(BASE_DIR)):
        raise ValueError("Access outside home directory is not allowed.")
    return full

@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response

@app.route("/api/health", methods=["GET"])
def health_check():
    return jsonify({"status": "ok", "os": "BreezeOS", "locale": "en_US.UTF-8"})

@app.route("/api/sysinfo", methods=["GET"])
def sys_info():
    try:
        mem = subprocess.check_output("free -m | awk 'NR==2{print $3\"/\"$2\" MB\"}'", shell=True, text=True, env=ENV).strip()
        load = subprocess.check_output("uptime -p", shell=True, text=True, env=ENV).strip()
        return jsonify({"status": "ok", "ram": mem, "uptime": load})
    except Exception as e:
        return jsonify({"status": "error", "output": str(e)})

@app.route("/api/exec", methods=["POST"])
def exec_command():
    data = request.get_json(silent=True) or {}
    cmd = (data.get("cmd") or "").strip()
    if not cmd:
        return jsonify({"status": "ok", "output": ""})
    try:
        completed = subprocess.run(
            cmd, shell=True, cwd=BASE_DIR, capture_output=True, text=True, timeout=25, env=ENV
        )
        output = (completed.stdout or "") + (completed.stderr or "")
        return jsonify({
            "status": "ok" if completed.returncode == 0 else "error",
            "returncode": completed.returncode,
            "output": output
        })
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "output": "Command timed out.\n"})
    except Exception as e:
        return jsonify({"status": "error", "output": f"Execution error: {str(e)}\n"})

@app.route("/api/volume", methods=["POST"])
def set_volume():
    data = request.get_json(silent=True) or {}
    try:
        level = max(0, min(100, int(data.get("level", 50))))
    except (ValueError, TypeError):
        level = 50
    subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"], env=ENV, capture_output=True)
    subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"], env=ENV, capture_output=True)
    return jsonify({"status": "ok", "volume": level})

@app.route("/api/wifi/scan", methods=["GET"])
def wifi_scan():
    try:
        res = subprocess.run(
            ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY,IN-USE", "dev", "wifi"],
            capture_output=True, text=True, timeout=12, env=ENV
        )
        networks = []
        seen = set()
        for line in res.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split(":")
            ssid = parts[0].strip() if len(parts) > 0 and parts[0].strip() else "Hidden Network"
            signal = parts[1].strip() if len(parts) > 1 else "0"
            security = parts[2].strip() if len(parts) > 2 and parts[2].strip() else "Open"
            in_use = (parts[3].strip() == "*") if len(parts) > 3 else False
            if ssid not in seen:
                seen.add(ssid)
                networks.append({"ssid": ssid, "signal": signal, "security": security, "active": in_use})
        return jsonify({"status": "ok", "networks": networks})
    except Exception as e:
        return jsonify({"status": "error", "output": str(e), "networks": []})

@app.route("/api/wifi/connect", methods=["POST"])
def wifi_connect():
    data = request.get_json(silent=True) or {}
    ssid = (data.get("ssid") or "").strip()
    password = (data.get("password") or "").strip()
    if not ssid:
        return jsonify({"status": "error", "output": "SSID is required."})
    cmd = ["nmcli", "dev", "wifi", "connect", ssid]
    if password:
        cmd += ["password", password]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=20, env=ENV)
    out = (res.stdout or "") + (res.stderr or "")
    return jsonify({"status": "ok" if res.returncode == 0 else "error", "output": out.strip()})

@app.route("/api/files", methods=["GET"])
def list_files():
    rel = request.args.get("path", "")
    try:
        target = safe_path(rel)
        os.makedirs(target, exist_ok=True)
        entries = []
        for name in sorted(os.listdir(target)):
            p = os.path.join(target, name)
            entries.append({
                "name": name,
                "is_dir": os.path.isdir(p),
                "size": os.path.getsize(p) if os.path.isfile(p) else 0
            })
        return jsonify({"status": "ok", "path": target, "entries": entries})
    except Exception as e:
        return jsonify({"status": "error", "output": str(e), "entries": []})

@app.route("/api/files/save", methods=["POST"])
def save_file():
    data = request.get_json(silent=True) or {}
    rel = data.get("path", "Documents/note.txt")
    content = data.get("content", "")
    try:
        target = safe_path(rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            f.write(content)
        return jsonify({"status": "ok", "saved": target})
    except Exception as e:
        return jsonify({"status": "error", "output": str(e)})

@app.route("/api/power", methods=["POST"])
def power_control():
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    if action == "shutdown":
        subprocess.Popen(["sudo", "/sbin/poweroff"])
        return jsonify({"status": "ok", "action": "shutdown"})
    elif action == "reboot":
        subprocess.Popen(["sudo", "/sbin/reboot"])
        return jsonify({"status": "ok", "action": "reboot"})
    return jsonify({"status": "error", "output": "Invalid power action."})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5555, threaded=True)
