"""Foreground MCP server for owner-operated test machines."""
import argparse
import base64
import os
import platform
import subprocess
import sys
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

VERSION = "0.3.0"
mcp = FastMCP("AnyConnector")
workspace = Path.home() / "AnyConnectorWorkspace"
programs = {}
jobs = {}
update_requests = {}
lock = threading.RLock()

def workspace_path(path):
    target = (workspace / path).resolve()
    if not target.is_relative_to(workspace):
        raise ValueError("Path outside configured workspace")
    return target


def detect_installation(executable=None, system=None, home=None, environ=None, frozen=None):
    """Classify the installed binary separately from its current process privileges."""
    system = system or platform.system()
    home = Path.home() if home is None else home
    environ = os.environ if environ is None else environ
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    exe = executable or sys.executable
    if not frozen:
        return {"scope": "source", "method": "python", "path": str(exe),
                "confidence": "high", "requires_elevation": None}
    # Pure path comparisons make the platform-specific classifier testable.
    from pathlib import PureWindowsPath, PurePosixPath
    path_type = PureWindowsPath if system == "Windows" else PurePosixPath
    path = path_type(str(exe))
    def under(root):
        return bool(root) and path.is_relative_to(path_type(str(root)))
    if system == "Windows":
        # The installer writes an explicit registry record for each install mode.
        if platform.system() == "Windows":
            import winreg
            for hive, install_scope in ((winreg.HKEY_CURRENT_USER, "user"),
                                        (winreg.HKEY_LOCAL_MACHINE, "system")):
                for flag in (0, winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                    try:
                        with winreg.OpenKey(hive, r"Software\AnyConnector", 0, winreg.KEY_READ | flag) as key:
                            location, _ = winreg.QueryValueEx(key, "InstallLocation")
                        if path.parent == path_type(location):
                            return {"scope": install_scope, "method": "inno", "path": str(exe),
                                    "confidence": "high", "requires_elevation": install_scope == "system"}
                    except OSError:
                        pass
        if under(environ.get("LOCALAPPDATA")) or under(home):
            scope, method = "user", "inno_or_portable"
        elif any(under(environ.get(k)) for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData")):
            scope, method = "system", "inno_or_portable"
        else:
            scope, method = "unknown", "portable"
    elif under(home):
        scope, method = "user", "portable"
    elif under("/usr/local/bin") or under("/usr/bin") or under("/opt") or under("/Applications"):
        scope, method = "system", "pkg" if system == "Darwin" else "native_package"
    else:
        scope, method = "unknown", "portable"
    return {"scope": scope, "method": method, "path": str(exe), "confidence": "inferred",
            "requires_elevation": None if scope == "unknown" else scope == "system"}

@mcp.tool()
def installation_info() -> dict:
    """Report installation scope, executable location and current privileges independently."""
    result = detect_installation()
    if platform.system() == "Windows":
        import ctypes
        try:
            elevated = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except OSError:
            elevated = None
    else:
        elevated = os.geteuid() == 0
        result["effective_uid"] = os.geteuid()
        result["real_uid"] = os.getuid()
    result["process_elevated"] = elevated
    result["installation_requires_elevation"] = result.pop("requires_elevation")
    return result


def settings_path():
    # Owner preference is deliberately separate from the file transfer workspace.
    return Path.home() / ".anyconnector" / "settings.json"

def load_settings():
    try:
        value = json.loads(settings_path().read_text(encoding="utf-8"))
        return {"auto_update": isinstance(value, dict) and value.get("auto_update") is True}
    except (OSError, ValueError):
        return {"auto_update": False}

def save_auto_update(enabled):
    path = settings_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".settings-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"auto_update": bool(enabled)}, f, indent=2)
            f.write("\n")
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)

@mcp.tool()
def update_settings() -> dict:
    """Read the local owner's update preference and automatic application support."""
    info = installation_info()
    auto = load_settings()["auto_update"]
    return {"auto_update": auto, "scope": info["scope"],
            "automatic_application_supported": automatic_application_supported(info),
            "apply_on": "next_connector_launch",
            "setting_command": "AnyConnector --auto-update on or off (local terminal)"}

def automatic_application_supported(info):
    # Do not silently launch an installer requiring administrative privileges.
    return (info["scope"] == "user" and info["process_elevated"] is False
            and platform.system() in ("Linux", "Darwin", "Windows"))

@mcp.tool()
def system_info() -> dict:
    """Return platform and locally configured tools."""
    return {"version": VERSION, "system": platform.system(),
            "architecture": platform.machine(), "release": platform.release(),
            "workspace": str(workspace), "programs": sorted(programs),
            "installation": installation_info(), "auto_update": load_settings()["auto_update"]}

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

def installer_name(scope=None):
    system, arch = platform.system(), platform.machine().lower()
    scope = scope or detect_installation()["scope"]
    if scope in ("source", "unknown"):
        raise ValueError("Installation scope is not known; use an installed package or a local update")
    if scope == "user" and system != "Windows":
        if system == "Darwin" and arch in ("arm64", "aarch64", "x86_64"):
            return "AnyConnector-macos-" + ("arm64" if arch != "x86_64" else "x64") + "-user"
        if system == "Linux" and arch in ("amd64", "x86_64"):
            ids = platform.freedesktop_os_release()
            names = (ids.get("ID", "") + " " + ids.get("ID_LIKE", "")).split()
            if any(i in names for i in ("rhel", "fedora", "rocky", "almalinux", "centos")):
                return "AnyConnector-rhel9-x64-user"
            if any(i in names for i in ("ubuntu", "debian")):
                return "AnyConnector-ubuntu-x64-user"
        raise ValueError("No compatible per-user binary")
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

@mcp.tool()
def request_update() -> dict:
    """Start staging the official matching GitHub release without blocking the MCP request."""
    info = installation_info()
    pattern = installer_name(info["scope"])
    request_id = uuid.uuid4().hex
    with lock:
        if any(r["status"] == "running" for r in update_requests.values()):
            raise ValueError("An update request is already running")
        update_requests[request_id] = {"status": "running", "installation": info}
    def worker():
        try:
            release = latest_release()
            result = (stage_release(release, pattern) if release is not None else
                      {"status": "no_release", "installed": VERSION})
            result["installation"] = info
            if result["status"] == "staged":
                result["auto_update"] = load_settings()["auto_update"]
                if result["auto_update"] and automatic_application_supported(info):
                    result["next_step"] = "Verified update will be applied automatically on the next connector launch."
                else:
                    result["next_step"] = "Run AnyConnector --apply-update in a local terminal to review and install."
        except Exception as exc:
            result = {"status": "failed", "error": str(exc), "installation": info}
        with lock:
            update_requests[request_id] = result
    threading.Thread(target=worker, daemon=True).start()
    return {"request_id": request_id, "status": "running", "installation": info}

@mcp.tool()
def update_status(request_id: str) -> dict:
    """Get the status of an asynchronous release staging request."""
    with lock:
        return dict(update_requests[request_id])

def install_user_binary(package, target, expected_digest):
    """Replace a Unix user installation atomically after verifying the staged bytes."""
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=".anyconnector-update-")
    try:
        digest = hashlib.sha256()
        with os.fdopen(fd, "wb") as destination, package.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
                destination.write(chunk)
            destination.flush()
            os.fsync(destination.fileno())
        if digest.hexdigest() != expected_digest:
            raise ValueError("Staged installer changed before application")
        os.chmod(name, 0o755)
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)

def automatic_startup_update():
    """Apply opted-in official releases before accepting any MCP requests."""
    if not load_settings()["auto_update"]:
        return False
    info = installation_info()
    if not automatic_application_supported(info):
        return False
    try:
        release = latest_release()
        if release is None:
            return False
        result = stage_release(release, installer_name(info["scope"]))
        if result["status"] != "staged":
            return False
        package = Path(result["path"])
        if platform.system() == "Windows":
            # The installed executable is locked while running on Windows.
            # The standard installer can proceed after this startup process exits.
            with package.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != result["sha256"]:
                    raise ValueError("Staged installer changed before application")
            subprocess.Popen([str(package), "/CURRENTUSER", "/SILENT", "/NORESTART",
                              "/NORESTARTAPPLICATIONS", "/LOG"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
            print("AnyConnector update installer started; reconnect after it completes.", file=sys.stderr)
            return True
        target = Path(info["path"])
        install_user_binary(package, target, result["sha256"])
        print("AnyConnector updated; restarting with the new executable.", file=sys.stderr)
        # PyInstaller 6 requires resetting its environment when replacing itself.
        env = os.environ.copy()
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        os.execve(str(target), [str(target), *sys.argv[1:]], env)
    except Exception as exc:
        print("Automatic update deferred: " + str(exc), file=sys.stderr)
    return False


def local_apply_update():
    """Owner-invoked update; no remote installer execution or privilege elevation."""
    if not sys.stdin.isatty():
        raise SystemExit("Run --apply-update in an interactive local terminal.")
    info = installation_info()
    scope = info["scope"]
    release = latest_release()
    if release is None:
        print("No published release.")
        return
    result = stage_release(release, installer_name(scope))
    if result["status"] != "staged":
        print(result["status"])
        return
    package = Path(result["path"])
    print("Update:", result["latest"], "scope:", scope, "verified package:", package)
    if not (load_settings()["auto_update"] and automatic_application_supported(info)) and input("Stop other AnyConnector instances, then type INSTALL to continue: ") != "INSTALL":
        print("Installation cancelled.")
        return
    system = platform.system()
    if system == "Windows":
        # Let the standard interactive installer preserve the selected install scope.
        arg = "/ALLUSERS" if scope == "system" else "/CURRENTUSER"
        subprocess.Popen([str(package), arg])
        return
    if scope == "user":
        target = Path(info["path"])
        install_user_binary(package, target, result["sha256"])
        print("Updated. Restart the connector.")
        return
    if system == "Darwin":
        cmd = ["/usr/sbin/installer", "-pkg", str(package), "-target", "/"]
    elif package.suffix == ".deb":
        cmd = ["/usr/bin/apt-get", "install", str(package)]
    elif package.suffix == ".rpm":
        cmd = ["/usr/bin/dnf", "install", str(package)]
    else:
        raise SystemExit("Unknown system package format.")
    # A local terminal is required; sudo, if necessary, retains native interactive authorization.
    if not info["process_elevated"]:
        cmd.insert(0, "sudo")
    subprocess.run(cmd, check=True)
    print("Updated. Restart the connector.")


def main():
    global workspace
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=VERSION)
    p.add_argument("--installation-info", action="store_true")
    p.add_argument("--apply-update", action="store_true")
    p.add_argument("--auto-update", choices=("on", "off", "status"))
    p.add_argument("--workspace", type=Path, default=workspace)
    p.add_argument("--program", action="append", default=[], metavar="NAME=ABSOLUTE_PATH")
    args = p.parse_args()
    if args.auto_update:
        if args.auto_update != "status":
            if not sys.stdin.isatty():
                p.error("Change auto-update in a local interactive terminal.")
            save_auto_update(args.auto_update == "on")
        print(json.dumps(update_settings(), indent=2))
        return
    if args.installation_info:
        print(json.dumps(installation_info(), indent=2))
        return
    if args.apply_update:
        local_apply_update()
        return
    workspace = args.workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    for item in args.program:
        name, sep, exe = item.partition("=")
        path = Path(exe)
        if not sep or not name or not path.is_absolute() or not path.is_file():
            p.error("--program requires NAME=ABSOLUTE_PATH to an existing executable")
        programs[name] = str(path.resolve())
    if automatic_startup_update():
        return
    mcp.run(transport="stdio")

if __name__ == "__main__":
    main()
