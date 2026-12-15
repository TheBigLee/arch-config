# Desktop configuration: replace Arch-Hyprland installer, flatten dotfiles

Date: 2026-11-29 · Status: draft for approval

## Intent

The Hyprland desktop on Freya and Thor was set up by the interactive
[Arch-Hyprland](https://github.com/LinuxBeginnings/Arch-Hyprland) installer
(whiptail dialogs) plus its "KooL" dotfiles (v2.3.27.7). That setup is not
reproducible from this repo, and its config is cluttered: about 6,400 lines of
Lua across 38 files in three layers (`lua/` helper engine, `configs/system_*`,
`UserConfigs/user_*`), plus hundreds of scripts, themes and variants that are
never loaded.

The user wants:

- the desktop **reproducible** from `arch-config` (Ansible) + `dot-chezmoi` (dotfiles), with no installer
- **less clutter**: one file per topic, no system/user split, nothing that isn't used
- the desktop to **look and behave exactly as it does now**

The user's own customizations are small (~40 lines, see "Customizations to keep").
Everything else is upstream KooL defaults that happen to be selected.

## Goals

1. Remove the Arch-Hyprland installer from the setup flow (`install.sh`, `hyprland` role, `hyprland_options` vars, `preset.conf`).
2. Desktop dotfiles live in `dot-chezmoi` and are applied by the existing `chezmoi` role.
3. Hyprland config is flattened into a few topic files with the effective (merged) values.
4. Only the current selection of every themeable component is kept.
5. System-level desktop setup (theme packages, `input` group, Thor's nouveau blacklist) lives in Ansible.

## Non-goals

- Restructuring the rest of the Ansible repo. That happens in the pyinfra port later.
- Changing the look, keybinds or behaviour (apart from the removed features below).
- Putting the wallpaper collection (`~/Pictures/wallpapers`, 131 files) in git.
- Dotfiles outside the desktop set (nvim, zsh, zellij are already in chezmoi and untouched).

## Anti-goals (failure even if it "works")

- Any visible difference in waybar, rofi, borders, animations, lock screen, GTK/Qt theming, or any changed or missing keybind that wasn't agreed below.
- Committing wallust-generated files: they change on every wallpaper switch and would churn git.
- Breaking Thor: Thor's monitor setup differs and hasn't been captured yet.

## Constraints

- Hyprland is configured in **Lua** (`~/.config/hypr/hyprland.lua`, `hl.config()`/`hl.monitor()`/`bind()` API). Keep Lua.
- Freya (laptop: eDP-1 1920x1200 + DP-1 3440x1440, lid handling) and Thor (desktop, NVIDIA) need different monitor config. Thor's current config is unknown, and Thor isn't accessible right now.
- wallust rewrites these files at runtime (targets in `~/.config/hypr/wallust/wallust.toml`):
  `hypr/wallust/wallust-hyprland.conf`, `hypr/rofi/wallust/colors-rofi.rasi`,
  `hypr/waybar/wallust/colors-waybar.css`, `quickshell/qml_color.json`,
  `cava/config` (the whole file), and kitty's `kitty-themes/01-Wallust.conf`.
- `dot-chezmoi` is a separate repo (`~/.local/share/chezmoi`, `git@github.com:TheBigLee/dot-chezmoi.git`).
- Uninstalling packages and deleting files on the live machine is the user's action. Claude proposes commands.

## Current selection to preserve (Freya, captured 2026-11-29)

| Component | Selected |
|---|---|
| waybar layout | `hypr/waybar/configs/TOP-Everforest-glass` (via symlink `waybar/config`) |
| waybar style | `hypr/waybar/style/Colored-Translucent.css` (via symlink `waybar/style.css`) |
| rofi theme | `hypr/rofi/themes/KooL_style-4.rasi` + imports `0-shared-fonts.rasi`, `00-terminal.rasi` |
| GTK theme | `Flat-Remix-GTK-Blue-Dark` (in `~/.themes`) |
| Icons | `Flat-Remix-Blue-Dark` (in `~/.icons`) |
| Cursor | `Bibata-Modern-Ice`, size 24 |
| Colour scheme / font | `prefer-dark` / `Adwaita Sans 11` |
| Kvantum | `catppuccin-mocha-blue` |
| Wallpaper | `~/Pictures/wallpapers/Dynamic-Wallpapers/Dark/Fuji-Dark.png` (awww) |
| Terminal | kitty, `~/.config/kitty/kitty.conf` (live file; differs from the `hypr/UserConfigs/kitty.conf` copy) |
| SDDM theme | `simple_sddm_2` (only visible after logout; autologin skips it) |
| Overview | `SUPER+A` → `scripts/OverviewToggle.sh` → Quickshell `overview`; `SUPER+CTRL+Tab` → `toggle-qs-hyprview.sh smartgrid` |

## Customizations to keep

- `user_settings.lua`: `dwindle.smart_split = true`
- `user_startup.lua`: `blueman-applet` enabled
- `monitors.lua` (Freya): eDP-1 `1920x1200@60` at `0x0`, DP-1 `3440x1440@59.97` at `1920x0`, scale 1, vrr 0
- `user_laptops.lua` (Freya): `enable_monitor()` wrapper (always sets `disabled = false`), and never disable the only display on lid close
- kitty: `cursor_trail 0`, `scrollback_lines 200000`

## Features removed (agreed)

- Rainbow borders (`UserScripts/RainbowBorders*.sh` and the "static rainbow border" bind)
- Weather (`UserScripts/Weather*`, the `waybar-weather` config and package)
- AGS (overview fallback; the `SUPER+CTRL+A` "Ags overview" bind; `ags` isn't installed)
- Arch-Hyprland installer and `~/Arch-Hyprland`
- Configs for apps that aren't installed: `ghostty`, `wezterm`, `nwg-dock-hyprland`, `yazi`

## Approaches considered

1. **Snapshot, then flatten (chosen).** Commit the current dotfiles to chezmoi unchanged first (reproducible immediately, safe fallback), then rewrite into topic files with the effective values, verified by diffing Hyprland's live state before/after.
2. **Prune, keep KooL layout.** Less work and risk, but keeps the three-layer structure the user wants gone.
3. **Fresh minimal rewrite.** Smallest result, but the look and keybinds would drift, contradicting "keep as is".

The user picked 1.

## Design

### Phase 0: baseline capture (Freya)

Before changing anything, dump Hyprland's live state into a scratch directory (not committed):

- `hyprctl -j binds`: all keybinds
- every config option value: loop over `hyprctl -j descriptions` names with `hyprctl -j getoption <name>`
- `hyprctl -j monitors`, `hyprctl -j workspacerules`, and window/layer rule dumps where `hyprctl` exposes them
- `hyprctl -j layers` and `hyprctl -j clients` with the usual apps open
- `gsettings` values from the table above, the Kvantum config, `fc-match monospace`
- screenshots: waybar, rofi, swaync panel, wlogout, hyprlock, the overview

The script lives in `arch-config` (e.g. `scripts/hypr-state-dump.sh`) so the same capture can be reused on Thor.

### Phase 1: snapshot into chezmoi

Add the desktop config to `dot-chezmoi` exactly as it is now:
`hypr`, `waybar` (resolve symlinks into real files), `rofi`, `kitty`, `swaync`, `wlogout`, `quickshell`, `wallust`,
`cava`, `btop`, `fastfetch`, `qt5ct`, `qt6ct`, `Kvantum`, `swappy`, `systemd/user` (only the desktop units/drop-ins:
`hyprpolkitagent`, `waybar` mask, `xdg-desktop-portal`; **not** `kharon`).

Excluded via `.chezmoiignore`:

- every wallust target listed under Constraints
- caches, `*.bak*`, `LegacyConfigs`, `wallpaper_effects`, the `v2.3.27.7` marker file
- `~/.config/hypr/wallpaper_effects/.wallpaper_*` (runtime state)

**Thor protection:** desktop files are ignored on any host other than Freya
(`.chezmoiignore` template on `.chezmoi.hostname`) until Thor's state is captured (Phase 6).

**Wallust bootstrap:** a chezmoi `run_onchange_` script sets the wallpaper (if none is set) and runs wallust once,
so the generated files exist on a fresh machine. The current wallpaper `Fuji-Dark.png` goes into chezmoi as the default.

Commit to `dot-chezmoi`. After this phase Freya is reproducible, before any cleanup.

### Phase 2: flatten Hyprland

Target layout:

```
~/.config/hypr/
  hyprland.lua    entry point: env, monitors (host block), startup, general/input/decoration/
                  animations/misc settings, sources keybinds.lua and rules.lua
  keybinds.lua    every bind, plain bind() calls, no helper engine
  rules.lua       window + layer + workspace rules
  hypridle.conf
  hyprlock.conf   (drop the -2k / -1080p variants unless the live one includes them)
  scripts/        only scripts referenced by kept binds, startup, waybar or rofi
  wallust/        wallust.toml + templates (generated output ignored)
```

- Values are the **effective** ones: where `system_*` and `user_*` both set something, the user value wins, exactly as today.
- Helpers in `lua/` (`keybind_helpers`, `submap_helper`, `user_*_helper`, ...) are inlined or replaced with plain calls. A tiny local helper is fine if it removes real repetition, but no generic engine.
- Monitor and laptop logic: a chezmoi template block per host. Freya gets the monitors + lid logic from "Customizations to keep". Thor's block is added in Phase 6.
- Submaps that exist today keep working with the same keys.

### Phase 3: flatten the other components

- **waybar:** one `config` (`TOP-Everforest-glass` content, minus the weather module) + one `style.css` (`Colored-Translucent.css` + its imports inlined except the wallust colours file). Put them at `~/.config/waybar/` directly; drop `hypr/waybar/configs/*` and `style/*`.
- **rofi:** one `config.rasi` with `KooL_style-4` and the two imports inlined; the wallust colour import stays an import. Other themes are deleted. Any rofi menus that kept scripts call keep their `.rasi`.
- **kitty:** `kitty.conf` + the wallust theme include; delete the other `kitty-themes`.
- **swaync, wlogout, quickshell (overview + qs-hyprview only), cava, btop, fastfetch, swappy, qt5ct/qt6ct, Kvantum:** keep the active config only; delete alternative themes and layouts.

### Phase 4: prune scripts

Keep a script only if it's reachable from a kept bind, startup entry, waybar module, rofi menu or another kept
script. Everything else is deleted, including the removed features. Script paths change from
`UserScripts/` + `scripts/` to `scripts/` only; all references are updated.

### Phase 5: Ansible

- Replace the `hyprland` role with a `desktop` role:
  - packages (AUR): `flat-remix-gtk`, `flat-remix`, `bibata-cursor-theme-bin`, `kvantum-theme-catppuccin-git` (replacing the copies in `~/.themes`, `~/.icons`, `~/.config/Kvantum`)
  - user in the `input` group
  - Thor only: nouveau blacklist (`/etc/modprobe.d/`), contents taken from Thor in Phase 6
  - **SDDM theme `simple_sddm_2` is kept (user decision).** It's installed today by a `git clone` of
    `https://github.com/LinuxBeginnings/simple-sddm-2.git` into `/usr/share/sddm/themes/simple_sddm_2`. The role
    does the same with the `git` module, pinned to a commit, and declares the theme's dependencies
    `qt6-svg`, `qt6-virtualkeyboard`, `qt6-multimedia-ffmpeg`. Theme settings move from the installer-written
    `/etc/sddm.conf` (`[Theme] Current=simple_sddm_2`, `[General] InputMethod=qtvirtualkeyboard`) into the
    role's `/etc/sddm.conf.d/` file next to the existing autologin config. The builder diffs the installed
    theme against upstream in case the installer changed `theme.conf`, and carries any changes over.
  - gsettings for GTK theme, icons, cursor, colour scheme, font (as the user, via `dconf`/`gsettings`)
- Remove `waybar-weather` from `aur_packages`.
- `install.sh`: drop `run_hyprland_installer`. Remove `hyprland_options` / `hyprland_option_overrides` from vars and host_vars, and update the README.
- After verification the user deletes `~/Arch-Hyprland`, `~/.themes/Flat-Remix-*`, `~/.icons/{Flat-Remix-*,Bibata-Modern-Ice}`.

### Phase 6: Thor

When Thor is accessible: run the Phase 0 capture there, add Thor's monitor block and nouveau blacklist,
lift the Thor ignore, apply, and compare against Thor's baseline.

### Verification (per phase, on Freya)

- After Phases 2 to 4: re-run the capture and diff against the baseline. The only allowed differences are the removed binds (rainbow border, AGS overview, weather) and script paths in bind commands. Option values, monitors and rules must be identical.
- Visual check against the Phase 0 screenshots.
- Clean-apply test: `chezmoi apply` into an empty destination (`--destination`), plus a login as a fresh test user, to prove nothing depends on leftover files.

## Calls made by Claude (user to check)

- Theme assets come from AUR packages instead of copies in `~/.themes` / `~/.icons`. They're the same themes; the visual check confirms.
- Thor is excluded from the desktop dotfiles until its state is captured, so Freya's monitor config can't land on Thor.
- wallust output is generated on the machine (chezmoi bootstrap script), not committed.
- Only the current wallpaper goes into chezmoi.
- The capture script is committed to `arch-config` so it can be reused on Thor.
- Configs for apps that aren't installed (ghostty, wezterm, nwg-dock, yazi) are dropped.

## Left to the builder

- Exact Lua structure inside the three files, naming and ordering.
- How option values are dumped (`hyprctl` coverage varies; fill gaps by comparing the parsed config).
- Commit granularity in both repos (one commit per phase minimum).
