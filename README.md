# AnyConnector

Python MCP development connector for owner-operated test machines. Foreground stdio process, not a background service. Connect via an explicitly configured private MCP tunnel; no public listener.

## Install without Python

Download an artifact from a successful [Build installers run](https://github.com/AkitaAttribute/AnyConnector/actions) or a tagged release. Windows: run the setup EXE and select current user or all users. macOS: open the PKG. Ubuntu/Debian: install the DEB with apt. Rocky/Alma/RHEL 9: install the RPM with dnf. Packages are initially unsigned. Windows and Linux are x64; macOS supports x64 and arm64. System-wide Unix packages install at /usr/local/bin/AnyConnector. For a per-user Unix install, download the matching -user standalone binary, create ~/.local/bin, and install it there as AnyConnector with executable permission.

## Run from source

Use Python 3.12 in a virtual environment, install requirements.txt with pip, then run python anyconnector.py --help.

## Connect

Configure OpenAI Secure MCP Tunnel to launch the executable as a stdio upstream with the desired --workspace and repeated --program NAME=ABSOLUTE_PATH arguments. The tunnel client is separate from the installer and needs account configuration. See https://developers.openai.com/api/docs/guides/secure-mcp-tunnels and https://developers.openai.com/api/docs/guides/custom-mcp-server. MCP Inspector may also launch the executable locally.

## Tools

system_info, installation_info, start_job, job_output, stop_job, forget_job, list_files, read_file, write_file, check_update, stage_update, request_update, update_status. Jobs have no execution deadline. Output and file transfers are chunked. File operations are scoped to a workspace. Programs must be locally configured. Programs themselves are not sandboxed; they run as the launching user. No privilege escalation or hidden startup persistence.

check_update reports the official GitHub release and installer metadata. stage_update selects the matching platform installer from the fixed repository's stable releases, verifies GitHub's SHA-256 asset digest, and stages it outside the transfer workspace. request_update stages asynchronously; update_status reports progress and results. installation_info reports user/system/source/unknown, executable path, confidence, installer type, process elevation and Unix UID. The updater chooses the release asset based on the installed scope, not the process privilege. After a remote update request, run AnyConnector --apply-update in a local terminal to review the verified package and confirm installation. Windows opens the interactive installer in the original install mode; Unix per-user binaries are replaced atomically; system packages use their normal local package managers and sudo if needed. Restart the connector after installation. An official release must exist for staging to work. Connector registration remains separate.

## Development

Run python -m unittest discover -s tests -v. GitHub Actions builds and smoke-tests standalone executables and uploads installers on pushes, pull requests and manual runs. Successful main builds publish a GitHub release with SHA-256 checksums for a new VERSION in anyconnector.py; an existing release is never overwritten. A manually created v* tag must match VERSION. Package versions are derived from the executable's version.
