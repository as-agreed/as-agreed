# Security

As-Agreed runs on your machine. It keeps no account, sends no telemetry, and makes no network call. A test fails the build if the code imports a known network module. The record of what you agreed is a file on your disk, and it stays there.

## What to report

- A way to make the library write outside its run folder, or read a file it was not given.
- A way to switch off or skip the check on purpose, so that a step runs unchecked.
- Anything in a released package that should not be there.

A wrong comparison is an ordinary bug, not a security report. Post it in issue #6.

## How to report

Write to [hello@bizbuilderai.com](mailto:hello@bizbuilderai.com). Please do not open a public issue for a report that is only safe in private. Include the version (`pip show as-agreed`), your Python version, and the command you ran.

## Scope

The latest release line only. The plugin for Claude Code follows the same address and the same rules.
