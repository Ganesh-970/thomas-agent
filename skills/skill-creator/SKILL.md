---
name: skill-creator
description: Create or update a reusable personal or project SKILL.md workflow for Thomas Agent.
---

# Skill Creator

Use this skill when the user wants to create or refine a reusable Thomas Agent skill:

1. **Clarify the workflow**: Ask or infer the skill name (kebab-case), one-line description, trigger conditions, required tools, and expected output format.
2. **Draft `SKILL.md`** with YAML frontmatter:
   ```markdown
   ---
   name: my-skill-name
   description: Short one-line summary of when to use this skill.
   ---

   # My Skill Name

   Step-by-step instructions...
   ```
3. **Keep it actionable**: Use numbered steps, concrete verification checks, edge cases, and examples.
4. **Save to disk**:
   - Personal (all projects on this device): `~/.thomas-agent/skills/<skill-name>/SKILL.md`
   - System / project-local: `<project_root>/skills/<skill-name>/SKILL.md`
5. **Verify**: Run `list_skills` or check the **Skills** tab in the WebUI to confirm it loads cleanly.
