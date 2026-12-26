# HD modification progress

Start with [the first 1.0 release candidate](RELEASE_1080P_200X200.md) and
[the Windows setup guide](INSTALL.md). The launcher opens at 1920×1080.
That build and the 200×200 skirmish remain experimental. The
[validation runbook](FINISH_LINE_RUNBOOK.md) lists the separate checks for
a change in status.

The former detailed runtime-progress diary has been removed from the public
repository. It depended heavily on historical local captures and
workstation-specific reverse-engineering evidence that is no longer a public
project input.

Current public state is represented by:

- source code under `src/`;
- the launcher resolution registry;
- source-only tests and CI;
- [the public handoff](AGENT_HANDOFF.md);
- concise topic documentation under `docs/hd/`.

Keep raw captures and runtime files private. Publish only concise results tied to an exact build.
