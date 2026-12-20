# Changelog

This changelog only contains the changes that are unreleased. For changes for individual releases, please visit the
[releases](https://github.com/ATLauncher/ATLauncher/releases) page on GitHub.

## 3.4.43.1

### New Features

- MC OS: Add Mods has an MC OS source, listing the mods released on github.com/MCOperatingSystem for the
  instance's Minecraft version and loader, with an Update button when a newer release is out
- MC OS: CurseForge mods come back when the launcher is built with MC OS's own CurseForge API key
- MC OS: Play hands the instance to Prism Launcher, which stays hidden (only the game shows)
- MC OS: Minecraft updater, run at every boot: updates mods from Modrinth, moves packs to newer Minecraft
  versions when every mod is out for them, adds Multi Keybinds, and keeps updates only if a hidden offline test of
  the game doesn't crash
- Create Pack: Easy setup installs a ready made pack for what you like to do (building, PvP, technical, survival)
- Linux packages (rpm, deb, Arch, AppImage, Flatpak) that install Prism Launcher along with the launcher
- MC OS: Skin tab to change the skin and cape of the Microsoft account you play with
- MC OS: crash helper: when the game crashes or won't start, says what broke in plain words, fixes it by itself
  where it safely can (missing mods, wrong mod versions, loader, Java, memory) and offers to play again
- MC OS: mcos-build.json, so the MCOS Store can build the launcher from source (Advanced mode)
- Easy setup packs are one mod each for now: Axiom (building), VexBot (PvP), Carpet (technical), Jade (survival)
- MC OS: CI checks the store's Build from source on Arch, Fedora and Debian
- MC OS: no false "Already Running"; a game stuck closing can be ended from the Play dialog
- MC OS: new MC OS mod releases show up in Add Mods within a couple of minutes (shorter list cache)
- MC OS: instances are set up in Prism right after mods change, so Play has nothing left to prepare

### Fixes

- MC OS: Play starts the game again (hidden Prism was stuck on setup questions); says why if it can't
- MC OS: Play can be pressed again after a game started through Prism (it stayed dead until a restart)
- MC OS: Play shows a "Starting" window until the game window is up
- MC OS: no more false "The Game Didn't Start" when Prism was already running; Play says when the game is already open
- MC OS: Play no longer goes to a leftover hidden Prism (stuck "Getting Minecraft ready", "didn't start" with only Prism window noise)
- MC OS: Add Mods lists MC OS mods fast (one file from the MCOS Store instead of many GitHub API calls)
- MC OS: no false "Minecraft crashed" after quitting normally (or while the game still runs)

### Misc

- MC OS: every merge to main publishes a release by itself (no tag needed)
- Linux icon now uses the logo version made for dark panels (white "Launcher" text)
- MC OS: Multi Keybinds builds now come from github.com/MCOperatingSystem/multi-keybinds
- New splash screen and default pack picture
