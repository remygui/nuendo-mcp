# Security and access

Bind Reader to loopback only. Keep Reader's default access at `observe`. Store the shared Reader key in the local `access.json` with owner-only permissions. Never commit the key or copy it into an Agent config. Use one unified MCP process at a time. The process lock coordinates only clients using this implementation under the same OS account.

The `assist` mode permits supported reversible changes. It does not make unsupported Reader operations safe. Check every batch result and read back the target before retrying a partial or disconnected operation.

Report security issues privately to the repository maintainer before opening a public issue.
