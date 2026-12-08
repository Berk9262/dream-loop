"""Archive committed files; apply bounded patches; run owner-chosen checks offline."""
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from uuid import uuid4

from .providers import StopRun

GIT_ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}


def git(cwd, *args, input=None, check=True):
    return subprocess.run(["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.autocrlf=false",
                           "-c", "core.filemode=true", "-C", str(cwd), *args],
                          input=input, capture_output=True, check=check, timeout=60, env=GIT_ENV)


def relative(path):
    if not isinstance(path, str) or not path or "\\" in path or "\x00" in path:
        raise StopRun("Ungültiger relativer Dateipfad.")
    parts = path.split("/")
    if any(p in {"", ".", "..", ".git", ".dream-loop"} for p in parts) or ":" in path:
        raise StopRun(f"Pfad ist nicht zugelassen: {path!r}")
    return path


def png(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 4_000_000:
        raise StopRun(f"PNG fehlt oder ist größer als 4 MB: {path.name}")
    data = path.read_bytes()
    if len(data) < 33 or not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        raise StopRun(f"Keine PNG-Datei: {path.name}")
    if any(not 1 <= int.from_bytes(data[offset:offset+4], "big") <= 2048 for offset in (16, 20)):
        raise StopRun(f"PNG-Abmessungen müssen je Achse zwischen 1 und 2048 liegen: {path.name}")
    return data


def prepare(repo, base, dest):
    dest.mkdir()
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["git", "-C", str(repo), "archive", base], stdout=archive,
                       stderr=subprocess.PIPE, check=True, timeout=120, env=GIT_ENV)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as tar:
            tar.extractall(dest, filter="data")
    git(dest, "init", "--quiet", "--template=")
    git(dest, "add", "-f", "-A")
    git(dest, "-c", "user.name=Dream Loop", "-c", "user.email=local@dream-loop.invalid",
        "commit", "-qm", "Base snapshot", "--allow-empty")


def apply_patch(dest, proposal, allowed):
    if not isinstance(proposal, str) or not proposal.strip() or len(proposal.encode()) > 60_000:
        raise StopRun("Patch fehlt oder überschreitet 60 KB.")
    r = git(dest, "apply", "--index", "--whitespace=nowarn", "-", input=proposal.encode(), check=False)
    if r.returncode:
        raise StopRun("Patch ließ sich nicht anwenden: " + r.stderr.decode(errors="replace")[-1200:])
    entries = git(dest, "diff", "--cached", "--raw", "--no-renames", "-z").stdout.split(b"\0")
    if len(entries) < 3:
        raise StopRun("Patch enthält keine Änderung.")
    for meta, rawpath in zip(entries[:-1:2], entries[1::2]):
        path = relative(rawpath.decode())
        modes = meta[1:].split()[:2]
        if path.startswith((".github/", "dual_ai/")) or path in {"SKILL.md", "AGENTS.md", ".gitmodules"}:
            raise StopRun(f"Geschützter Projektpfad: {path}")
        if not any(path.startswith(rule) if rule.endswith("/") else path == rule for rule in allowed):
            raise StopRun(f"Nicht freigegebener Pfad: {path}")
        if any(m not in {b"000000", b"100644", b"100755"} for m in modes):
            raise StopRun(f"Nur normale Dateien sind erlaubt: {path}")
    patch = git(dest, "diff", "--cached", "--no-ext-diff", "--no-textconv",
                "--no-renames", "--binary", "--full-index").stdout.decode()
    if len(patch.encode()) > 60_000:
        raise StopRun("Normalisierter Patch überschreitet 60 KB.")
    return patch


def context_files(dest, paths):
    result = {}
    total = 0
    for p in paths:
        path = dest / relative(p)
        if not path.resolve().is_relative_to(dest.resolve()) or path.is_symlink() or not path.is_file():
            raise StopRun(f"Kontextdatei fehlt oder liegt außerhalb des Snapshots: {p}")
        total += path.stat().st_size
        if total > 48_000:
            raise StopRun("Kontextdateien zusammen auf 48 KB begrenzen.")
        result[p] = path.read_text()
    return result


class DockerChecks:
    def __init__(self, checks):
        if not shutil.which("docker"):
            raise StopRun("Docker fehlt. Für kostenfreie Installationstests den Demo-Modus verwenden.")
        self.images = {}
        for image in {c["image"] for c in checks}:
            result = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", image],
                                    capture_output=True, text=True, timeout=20)
            ident = result.stdout.strip()
            if result.returncode or not re.fullmatch(r"sha256:[0-9a-f]{64}", ident):
                raise StopRun(f"Lokales Docker-Image fehlt oder Docker ist nicht bereit: {image}")
            # Pin the tested image even if a local tag changes during the run.
            self.images[image] = ident

    def __call__(self, check, source, output):
        name = "dream-loop-" + uuid4().hex
        args = ["docker", "run", "--rm", "--name", name, "--pull=never", "--network=none",
                "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=256m",
                "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=128",
                "--memory=1g", "--cpus=2", "--user", f"{os.getuid()}:{os.getgid()}",
                "--workdir", "/project", "-e", "HOME=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1",
                "-e", "DREAM_LOOP_OUTPUT=/output",
                "--mount", f"type=bind,src={source},dst=/project,readonly",
                "--mount", f"type=bind,src={output},dst=/output",
                "--entrypoint", check["argv"][0], self.images[check["image"]], *check["argv"][1:]]
        try:
            with tempfile.TemporaryFile() as log:
                run = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT,
                                     timeout=check.get("timeout_seconds", 90))
                log.seek(max(0, log.tell() - 6000))
                return run.returncode, log.read(6000).decode(errors="replace")
        except subprocess.TimeoutExpired:
            return 124, "Prüfung hat ihr Zeitlimit erreicht."
        finally:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=20)


def check_config(config):
    if not isinstance(config, dict):
        raise StopRun("Konfiguration muss ein JSON-Objekt sein.")
    checks = config["checks"]
    allowed = config["allowed_paths"]
    if not isinstance(allowed, list) or not allowed or not isinstance(checks, list) or not checks:
        raise StopRun("Mindestens ein erlaubter Pfad und ein automatischer Check sind Pflicht.")
    for rule in allowed:
        relative(rule.removesuffix("/"))
    if not isinstance(config["context_paths"], list) or not config["context_paths"]:
        raise StopRun("Mindestens eine Kontextdatei ist erforderlich.")
    for p in config["context_paths"]:
        relative(p)
    ids = set()
    for c in checks:
        ident = c["id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", ident) or ident in ids:
            raise StopRun("Check-IDs müssen eindeutig sein und nur a-z, 0-9, _ oder - enthalten.")
        ids.add(ident)
        if not re.fullmatch(r"[A-Za-z0-9/_.:@-]+", c["image"]) or c["image"].startswith("-"):
            raise StopRun("Docker-Image ungültig.")
        if not isinstance(c["argv"], list) or not c["argv"] or not all(isinstance(a, str) and a for a in c["argv"]):
            raise StopRun("argv muss eine Liste aus nichtleeren Argumenten sein.")
        timeout = c.get("timeout_seconds", 90)
        if type(timeout) is not int or not 1 <= timeout <= 600:
            raise StopRun("Check-Timeout muss zwischen 1 und 600 Sekunden liegen.")
    if "visual" in config:
        v = config["visual"]
        if v["check_id"] not in ids or not re.fullmatch(r"[A-Za-z0-9_-]+\.png", v["screenshot"]):
            raise StopRun("Screenshot-Name oder zugehörige Check-ID ungültig.")
