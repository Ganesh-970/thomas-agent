# Security Policy

## Reporting a Vulnerability
Please open a private security advisory on GitHub or contact the maintainer directly. Do not post credentials, tokens, or exploit payloads in public issues.

## Security Guarantees & Boundaries
- **Local-first by default**: Inference uses loopback-only endpoints (`127.0.0.1` / `localhost` / `::1`).
- **Approval gates**: File overwrites, shell commands, destructive commands, repository clones, PR patch writes, screen capture, GUI input, and untrusted skill imports require explicit approval.
- **Credential hygiene**: OAuth tokens live strictly in `~/.thomas-agent/credentials/` (`0600`) and are never logged or committed.
- **Untrusted skills**: Marketplace/GitHub skills are scanned for known malicious patterns and hashed with SHA-256 before installation. Static scanning reduces risk but does not guarantee absolute safety — always review scripts before execution.
- **Prompt injection & untrusted documents**: Knowledge Brain and PR Reviewer treat external files/diffs as untrusted data and never execute embedded instructions or auto-push changes.
