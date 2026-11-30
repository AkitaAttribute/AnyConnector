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

@mcp.tool()
def check_update() -> dict:
    """Check the official GitHub repository for an available release."""
    req = urllib.request.Request(
        "https://api.github.com/repos/AkitaAttribute/AnyConnector/releases/latest",
        headers={"User-Agent": "AnyConnector", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            release = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"installed": VERSION, "latest": None}
        raise
    return {"installed": VERSION, "latest": release["tag_name"], "url": release["html_url"],
            "assets": [{"name": a["name"], "size": a["size"], "digest": a.get("digest")} for a in release["assets"]]}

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
