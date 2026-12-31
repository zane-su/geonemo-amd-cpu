# Security for local services

**English** | [简体中文](docs/zh-CN/SECURITY.md)

The default configuration targets a single-user Linux workstation. Services bind to `127.0.0.1`, and REST runs with `AUTH_ENABLED=0`. Other processes on the same host can reach these endpoints. Keep the loopback bindings and configure authentication and access controls separately before allowing access from other hosts.

## Interface permissions

HTTP MCP exposes eight query tools. GKB writes and Maritime detection each have a separate local stdio entry point. The client uses `Bearer local` as a development placeholder. REST and MCP have independent permission settings.

## Local files and credentials

- Run the installer and services as a regular user. PostgreSQL uses a Unix socket. Initialization creates the database password and MCP delegation key under `local/geo/private/`.
- When sharing an error, keep the relevant diagnostics and remove credentials, proxy addresses and personal paths. Process environments, full logs, browser storage and database backups can contain private information.
- Check model and package versions against the [source inventory](THIRD_PARTY.md). The installer verifies checksums for selected files. Some Maritime dependencies use version pins.

## Reporting a vulnerability

Contact the maintainer privately with the affected version, steps to reproduce, impact and redacted error messages. If you have no private contact channel, open an issue asking how to reach the maintainer. Keep vulnerability details and data private.

[Installation and troubleshooting](docs/setup.md) · [Third-party sources](THIRD_PARTY.md)
