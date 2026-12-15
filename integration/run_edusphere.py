"""One-command launcher for the complete EduSphere integrated platform (Portal + 3 standalone backends)."""

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

SERVICES = [
    ("Academic360", ROOT_DIR / "website1_academic360", 5001),
    ("TeachMate", ROOT_DIR / "website2_teachmate", 5002),
    ("SyllabusSync", ROOT_DIR / "website3_syllabussync", 5003),
    ("EduSphere Portal", ROOT_DIR / "integration" / "portal", 5000),
]


def _is_port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def main() -> None:
    procs: list[tuple[str, subprocess.Popen]] = []
    env = os.environ.copy()

    try:
        for name, folder, port in SERVICES:
            if _is_port_open(port):
                print(f"[EduSphere] {name} already listening on port {port}.")
                continue

            python_exe = folder / ".venv" / "Scripts" / "python.exe"
            if not python_exe.exists():
                python_exe = Path(sys.executable)

            print(f"[EduSphere] Starting {name} on http://127.0.0.1:{port} ...")
            proc = subprocess.Popen(
                [str(python_exe), "app.py"],
                cwd=str(folder),
                env=env,
            )
            procs.append((name, proc))

        # Wait briefly for ports to bind
        deadline = time.time() + 10
        while time.time() < deadline:
            if all(_is_port_open(port) for _, _, port in SERVICES):
                break
            time.sleep(0.3)

        print("\n[EduSphere] Platform ready at: http://127.0.0.1:5000")
        print("[EduSphere] Press Ctrl+C to stop all EduSphere processes started by this launcher.\n")

        while True:
            for name, proc in procs:
                if proc.poll() is not None:
                    print(f"[EduSphere] Warning: {name} exited with code {proc.returncode}.")
                    return
            time.sleep(1)

    except KeyboardInterrupt:
        print("\n[EduSphere] Stopping started services...")
    finally:
        for name, proc in procs:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
        print("[EduSphere] Stopped.")


if __name__ == "__main__":
    main()
