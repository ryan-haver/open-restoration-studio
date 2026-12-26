# Security

Use the latest main branch on a trusted, private system. Review each update before using it with production media.

## Report privately

Use **Security → Report a vulnerability** on GitHub. Include the affected revision, platform, observed behavior and a minimal reproduction with disposable data. If private reporting is unavailable, open an issue requesting a private contact method without disclosing the finding. Never post real media, credentials, voice samples, paths, logs or project bundles.

## Operating boundaries

Keep the desktop services on loopback. Restrict access to the workstation and browser profile. For containers, isolate the network and restrict access to the intended operator. Treat source files, model environments, provider manifests, backups and local configuration as trusted inputs. Keep dependencies and media tools updated. Store secrets separately and review exports before sharing.

For [team pilots](docs/studio-rollout.md), the private gateway owns authentication and session revocation. Restrict Studio to that gateway and isolated probes. Each workspace is one trust boundary. All members can read media and retrieve shared recordings. Use a separate workspace, storage and browser profile for each independent client. Protect ledgers and backups like original performances.
