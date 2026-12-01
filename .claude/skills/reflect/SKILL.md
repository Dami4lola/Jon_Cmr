---
name: reflect
description: End-of-session review that turns this session's mistakes and corrections into short rules in CLAUDE.md. Run with /reflect before closing a session.
disable-model-invocation: true
---

Review this whole session and update the project's memory so the next session doesn't repeat today's mistakes.

1. **Collect evidence from this session only:**
   - corrections the user made ("no, do it this way", "that's wrong")
   - hook failures (syntax errors, failed tests, migration warnings) and what fixed them
   - commands that failed, then worked after a change
   - anything you had to redo or explain twice

2. **Keep only lessons that will happen again.** A one-off typo is not a lesson. "Run `backend/scripts/dev-db.sh`, not `alembic upgrade head`, on an empty database" is.

3. **Write each lesson as one rule:** imperative, under 20 words, naming the exact file, command or table.

4. **Edit the `## Lessons` section of CLAUDE.md:**
   - add the new rules
   - merge rules that say the same thing
   - delete rules that are now wrong or no longer apply
   - keep the section to 25 rules or fewer, and CLAUDE.md under 150 lines
   - don't add emphasis like "IMPORTANT" or "NEVER EVER"; plain rules are followed fine

5. **A repeatable multi-step procedure** (e.g. "add a guarded Alembic migration") belongs in a skill, not a rule. Describe the skill you'd suggest, but don't create it without asking.

6. **Show the diff** of CLAUDE.md with a one-line reason for each change. Don't commit; the user reviews it.

If nothing in this session is worth keeping, say so and change nothing.
