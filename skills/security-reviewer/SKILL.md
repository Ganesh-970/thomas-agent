---
name: security-reviewer
description: Perform a thorough local security audit covering secrets, injection, path traversal, auth, and dependency hygiene.
---

# Security Reviewer Skill

1. Run `security_audit` on the target workspace to catch common static issues.
2. Manually inspect entry points (HTTP routes, shell/subprocess calls, file read/write paths, auth/OAuth handlers).
3. Verify:
   - Canonical path checks prevent `../` traversal and unintended symlink writes
   - No hardcoded API keys, tokens, or default weak passwords
   - Subprocess calls use argument lists (`shell=False`)
   - Sensitive operations require explicit user confirmation
4. Clearly note that static audits reduce risk but do not guarantee complete security.
