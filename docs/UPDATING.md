# Updating As-Agreed

As-Agreed comes in two copies: the Claude Code plugin and the terminal command (`pip`). Keep both on the same version. When they differ, the band and the confirm name both versions and give the line that aligns them.

## Update by hand

1. In a terminal: `python3 -m pip install -U as-agreed`
2. In a terminal: `claude plugin marketplace update as-agreed`
3. In a terminal: `claude plugin update as-agreed`
4. In Claude Code: `/reload-plugins`, or close Claude Code and open a new session.
5. Check: `as-agreed --version` and the version on the band read the same.

Step 2 comes first. Without it, step 3 reads the old listing and answers "already at the latest version"; nothing is updated.

## Let Claude Code update the plugin for you

Claude Code updates a plugin by itself only when its marketplace has auto-update on. For a marketplace outside Anthropic's own, such as ours, it is off until you turn it on.

- Once, in Claude Code: `/plugin`, then the Marketplaces tab, then turn on auto-update for `as-agreed`.
- Or add this to `~/.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "as-agreed": {
      "source": { "source": "github", "repo": "as-agreed/as-agreed" },
      "autoUpdate": true
    }
  }
}
```

Claude Code checks within ten minutes of your first message in a session (its docs, read 2026-12-10). When it updated the plugin, it says `Plugin updated: as-agreed · Run /reload-plugins to apply`. Run it, or the new version loads at your next start. The terminal copy still needs step 1 above.

Nothing in As-Agreed opens a network connection to check for a new version. Claude Code does the fetch.

## For a team

An admin puts the same entry in the managed settings, with `enabledPlugins`. Every teammate then gets the plugin and its updates:

```json
{
  "extraKnownMarketplaces": {
    "as-agreed": {
      "source": { "source": "github", "repo": "as-agreed/as-agreed" },
      "autoUpdate": true
    }
  },
  "enabledPlugins": {
    "as-agreed@as-agreed": true
  }
}
```

When the managed settings set `autoUpdate`, a teammate's own toggle cannot turn it off. A repository can carry the same two keys in `.claude/settings.json`; each teammate then runs `claude plugin install as-agreed@as-agreed --scope project` once per clone.

## Why each release changes the plugin's version

Claude Code gives you a new copy only when the `version` in the plugin's manifest changes. Every As-Agreed release changes it. A test in the release refuses a kit whose plugin version differs from the package version.
