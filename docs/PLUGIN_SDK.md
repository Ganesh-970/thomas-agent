# Thomas Agent Plugin Developer SDK

Build validated, permission-scoped plugins cleanly with `localagent.plugin_sdk`:

```python
from localagent.plugin_sdk import ThomasPlugin

plugin = ThomasPlugin(
    id="hello-world",
    name="Hello World",
    version="1.0.0",
    author="you",
    description="Minimal example plugin",
    permissions=["read"],
)

@plugin.tool("greet", "Return a friendly greeting", permission="read")
async def greet(args: dict) -> dict:
    return {"message": f"Hello, {args.get('name', 'developer')}!"}

print(plugin.validate())  # {"valid": True, "issues": [], "tool_count": 1}
print(plugin.manifest())
```

## Allowed Permission Scopes
- `read` — Read-only workspace/data inspection
- `write` — Create or edit files
- `exec` — Run local commands or scripts
- `network` — Make outbound HTTP requests
- `oauth` — Browser OAuth authorization
