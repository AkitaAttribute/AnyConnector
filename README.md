# AnyConnector

Python MCP development connector for owner-operated test machines. Foreground stdio process, not a background service. Connect via an explicitly configured private MCP tunnel; no public listener.

## Install without Python

Download an artifact from a successful [Build installers run](https://github.com/AkitaAttribute/AnyConnector/actions) or a tagged release. Windows: run the per-user setup EXE. macOS: open the PKG. Ubuntu/Debian: install the DEB with apt. Rocky/Alma/RHEL 9: install the RPM with dnf. Packages are initially unsigned. Windows and Linux are x64; macOS supports x64 and arm64. Unix executables install at /usr/local/bin/AnyConnector.

## Run from source

Use Python 3.12 in a virtual environment, install requirements.txt with pip, then run python anyconnector.py --help.

## Connect

Configure OpenAI Secure MCP Tunnel to launch the executable as a stdio upstream with the desired --workspace and repeated --program NAME=ABSOLUTE_PATH arguments. The tunnel client is separate from the installer and needs account configuration. See https://developers.openai.com/api/docs/guides/secure-mcp-tunnels and https://developers.openai.com/api/docs/guides/custom-mcp-server. MCP Inspector may also launch the executable locally.

## Tools

system_info, start_job, job_output, stop_job, forget_job, list_files, read_file, write_file, check_update, stage_update. Jobs have no execution deadline. Output and file transfers are chunked. File operations are scoped to a workspace. Programs must be locally configured. Programs themselves are not sandboxed; they run as the launching user. No privilege escalation or hidden startup persistence.

check_update reports the official GitHub release and installer metadata. stage_update selects the matching platform installer from the fixed repository's stable releases, verifies GitHub's SHA-256 asset digest, and stages it outside the transfer workspace. Stop the connector and install the staged package locally. The connector does not silently execute installers or elevate privileges. An official release must exist for staging to work.

## Development

Run python -m unittest discover -s tests -v. GitHub Actions builds and smoke-tests standalone executables and uploads installers on pushes, pull requests and manual runs. Tags v* publish a release with SHA-256 checksums once all builds succeed. Update version references before tagging.
