"""Foreground MCP server for owner-operated test machines."""
import argparse
import base64
import os
import platform
import subprocess
import tempfile
import threading
import uuid
import json
import hashlib
import re
import urllib.error
import urllib.request
from pathlib import Path

from mcp.server.fastmcp import FastMCP

VERSION = "0.1.0"
mcp = FastMCP("AnyConnector")
workspace = Path.home() / "AnyConnectorWorkspace"
programs = {}
jobs = {}
lock = threading.RLock()

def workspace_path(path):
    target = (workspace / path).resolve()
    if not target.is_relative_to(workspace):
        raise ValueError("Path outside configured workspace")
    return target

@mcp.tool()
def system_info() -> dict:
    """Return platform and locally configured tools."""
    return {"version": VERSION, "system": platform.system(),
            "architecture": platform.machine(), "release": platform.release(),
            "workspace": str(workspace), "programs": sorted(programs)}

@mcp.tool()
def start_job(program: str, arguments: list[str], cwd: str = ".") -> dict:
    """Start an owner-configured program without an execution deadline."""
    if program not in programs:
        raise ValueError("Program not configured locally")
    directory = workspace_path(cwd)
    fd, name = tempfile.mkstemp(prefix="anyconnector-", suffix=".log")
    os.close(fd)
    try:
        with open(name, "wb") as output:
            proc = subprocess.Popen([programs[program], *arguments], cwd=directory,
                                    stdin=subprocess.DEVNULL, stdout=output,
                                    stderr=subprocess.STDOUT, shell=False)
    except Exception:
        Path(name).unlink(missing_ok=True)
        raise
    job_id = uuid.uuid4().hex
    with lock:
        jobs[job_id] = (proc, name)
    return {"job_id": job_id, "pid": proc.pid}

@mcp.tool()
def job_output(job_id: str, offset: int = 0, max_bytes: int = 65536) -> dict:
    """Read job output and exit status; paginate with next_offset."""
    if offset < 0 or not 1 <= max_bytes <= 262144:
        raise ValueError("Invalid range")
    with lock:
        proc, name = jobs[job_id]
        with open(name, "rb") as f:
            f.seek(offset)
            data = f.read(max_bytes)
        code = proc.poll()
    return {"running": code is None, "exit_code": code,
            "next_offset": offset + len(data), "output": data.decode("utf-8", "replace")}

@mcp.tool()
def stop_job(job_id: str) -> dict:
    """Terminate a tracked process."""
    with lock:
        proc, _ = jobs[job_id]
        if proc.poll() is None:
            proc.terminate()
        return {"exit_code": proc.poll()}

@mcp.tool()
def forget_job(job_id: str) -> dict:
    """Remove the log of a completed job."""
    with lock:
        proc, name = jobs[job_id]
        if proc.poll() is None:
            raise ValueError("Job is still running")
        Path(name).unlink(missing_ok=True)
        del jobs[job_id]
    return {"removed": True}

@mcp.tool()
def list_files(path: str = ".") -> list[dict]:
    """List files in the configured workspace."""
    return [{"name": p.name, "directory": p.is_dir()} for p in sorted(workspace_path(path).iterdir())]

@mcp.tool()
def read_file(path: str, offset: int = 0, max_bytes: int = 65536) -> dict:
    """Read a workspace file as base64 chunks."""
    if offset < 0 or not 1 <= max_bytes <= 262144:
        raise ValueError("Invalid range")
    with workspace_path(path).open("rb") as f:
        f.seek(offset)
        data = f.read(max_bytes)
        size = os.fstat(f.fileno()).st_size
    return {"data_base64": base64.b64encode(data).decode("ascii"),
            "next_offset": offset + len(data), "size": size}

@mcp.tool()
def write_file(path: str, data_base64: str, offset: int = 0, overwrite: bool = False) -> dict:
    """Write a workspace file using base64 chunks."""
    data = base64.b64decode(data_base64, validate=True)
    if offset < 0 or len(data) > 262144:
        raise ValueError("Invalid range")
    target = workspace_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = "r+b" if offset else ("wb" if overwrite else "xb")
    with target.open(mode) as f:
        if offset:
            f.seek(0, os.SEEK_END)
            if f.tell() != offset:
                raise ValueError("Offset must match file length")
        f.write(data)
    return {"next_offset": offset + len(data)}

def latest_release():
    req = urllib.request.Request(
        "https://api.github.com/repos/AkitaAttribute/AnyConnector/releases/latest",
        headers={"User-Agent": "AnyConnector", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            release = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    return release

@mcp.tool()
def check_update() -> dict:
    """Check the official GitHub repository for an available release."""
    release = latest_release()
    if release is None:
        return {"installed": VERSION, "latest": None}
    return {"installed": VERSION, "latest": release["tag_name"], "url": release["html_url"],
            "assets": [{"name": a["name"], "size": a["size"], "digest": a.get("digest")} for a in release["assets"]]}

def installer_name():
    system, arch = platform.system(), platform.machine().lower()
    if system == "Windows" and arch in ("amd64", "x86_64"):
        return "AnyConnector-windows-x64-setup.exe"
    if system == "Darwin":
        if arch in ("arm64", "aarch64"):
            return "AnyConnector-macos-arm64.pkg"
        if arch == "x86_64":
            return "AnyConnector-macos-x64.pkg"
    if system == "Linux" and arch in ("amd64", "x86_64"):
        os_release = platform.freedesktop_os_release()
        ids = (os_release.get("ID", "") + " " + os_release.get("ID_LIKE", "")).split()
        if "debian" in ids or "ubuntu" in ids:
            return "AnyConnector-ubuntu-x64.deb"
        if any(i in ids for i in ("rhel", "fedora", "rocky", "almalinux", "centos")):
            return "anyconnector-*.x86_64.rpm"
    raise ValueError("No compatible installer for this platform")

def stage_release(release, pattern):
    import fnmatch
    assets = [a for a in release["assets"] if fnmatch.fnmatchcase(a["name"], pattern)]
    if len(assets) != 1:
        raise ValueError("Expected exactly one matching official installer")
    asset = assets[0]
    digest = asset.get("digest") or ""
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("No valid SHA-256 digest available")
    tag = release["tag_name"]
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Only stable version tags are supported")
    if tuple(map(int, tag[1:].split("."))) <= tuple(map(int, VERSION.split("."))):
        return {"installed": VERSION, "latest": tag, "status": "up_to_date"}
    name = asset["name"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise ValueError("Invalid installer filename")
    url = "https://github.com/AkitaAttribute/AnyConnector/releases/download/" + tag + "/" + name
    if asset["browser_download_url"] != url:
        raise ValueError("Unexpected release download origin")
    folder = Path.home() / ".anyconnector" / "updates" / tag
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    fd, temporary = tempfile.mkstemp(dir=folder, suffix=".partial")
    checksum = hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as f:
            with urllib.request.urlopen(url) as response:
                while chunk := response.read(1024 * 1024):
                    checksum.update(chunk)
                    f.write(chunk)
        if checksum.hexdigest() != digest[7:]:
            raise ValueError("Installer checksum mismatch")
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {"installed": VERSION, "latest": tag, "status": "staged",
            "path": str(target), "sha256": checksum.hexdigest(),
            "next_step": "Stop the connector and install the verified package locally."}

@mcp.tool()
def stage_update() -> dict:
    """Download and verify the official release installer for local owner installation."""
    release = latest_release()
    if release is None:
        return {"installed": VERSION, "latest": None, "status": "no_release"}
    return stage_release(release, installer_name())

def main():
    global workspace
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=VERSION)
    p.add_argument("--workspace", type=Path, default=workspace)
    p.add_argument("--program", action="append", default=[], metavar="NAME=ABSOLUTE_PATH")
    args = p.parse_args()
    workspace = args.workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    for item in args.program:
        name, sep, exe = item.partition("=")
        path = Path(exe)
        if not sep or not name or not path.is_absolute() or not path.is_file():
            p.error("--program requires NAME=ABSOLUTE_PATH to an existing executable")
        programs[name] = str(path.resolve())
    mcp.run(transport="stdio")

if __name__ == "__main__":
    main()
