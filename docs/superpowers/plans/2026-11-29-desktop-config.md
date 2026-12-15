# Desktop Config Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Arch-Hyprland installer with chezmoi-managed, flattened desktop dotfiles plus an Ansible `desktop` role, without changing the look or behaviour on Freya.

**Architecture:** First snapshot the live KooL dotfiles into `dot-chezmoi` unchanged (safe fallback), then flatten them in place. Every step is checked against a captured baseline of Hyprland's live state (`hyprctl` JSON dumps) and screenshots. System-level pieces move into a new Ansible `desktop` role replacing `hyprland`.

**Tech Stack:** Hyprland (Lua config), waybar, rofi, kitty, swaync, wlogout, Quickshell, wallust, awww, chezmoi, Ansible, bash, Python 3 (stdlib only).

**Spec:** `docs/superpowers/specs/2026-11-29-desktop-config-design.md`

## Global Constraints

- Two repos: `~/arch-config` (Ansible, scripts) and `~/.local/share/chezmoi` (`dot-chezmoi`). Commit in the repo that owns the change. **Nothing under `docs/` is committed** (user instruction): stage files by explicit path, never `git add -A` / `git add .` in `arch-config`.
- Freya only. Thor isn't accessible, so desktop files must be ignored by chezmoi on every host except `Freya` (Task 9 lifts this).
- Keep Hyprland config in Lua.
- wallust targets are never committed: `hypr/wallust/wallust-hyprland.conf`, `rofi/wallust/colors-rofi.rasi`, `waybar/wallust/colors-waybar.css`, `quickshell/qml_color.json`, `cava/config`, `kitty/kitty-themes/01-Wallust.conf` (paths after Task 5; adjust ignores when targets move).
- Selection to preserve: waybar `TOP-Everforest-glass` + `Colored-Translucent.css`; rofi `KooL_style-4`; GTK `Flat-Remix-GTK-Blue-Dark`; icons `Flat-Remix-Blue-Dark`; cursor `Bibata-Modern-Ice` 24; `prefer-dark`; font `Adwaita Sans 11`; Kvantum `catppuccin-mocha-blue`; wallpaper `Dynamic-Wallpapers/Dark/Fuji-Dark.png`; SDDM `simple_sddm_2`.
- Removed features: rainbow borders, weather (incl. `waybar-weather` package), AGS (`SUPER+CTRL+A` bind), installer, configs for ghostty/wezterm/nwg-dock-hyprland/yazi.
- Customizations to keep: `dwindle.smart_split = true`; `blueman-applet` autostart; Freya monitors eDP-1 `1920x1200@60` @ `0x0`, DP-1 `3440x1440@59.97` @ `1920x0`, scale 1, vrr 0; lid logic `enable_monitor()` + never disable the only display; kitty `cursor_trail 0`, `scrollback_lines 200000`.
- Commands needing root are run by the user (`! sudo ...`). Claude never uninstalls packages or deletes files outside the repos without the user's go-ahead.

## Review Focus

1. **Fresh machine, no wallust output yet:** Hyprland, waybar and rofi import generated colour files. On first login they must exist (bootstrap script), not produce config errors. Test in Task 3.
2. **Wallpaper change after migration:** switching wallpaper must recolour waybar/rofi/kitty/borders via the *new* target paths and leave `chezmoi status` clean. Test in Task 5.
3. **Lid closed / resume with and without DP-1:** the kept lid logic must still enable the panel and never leave a black screen. Test in Task 4.
4. **Scripts that rewrite managed files at runtime** (KooL theme/animation/wallpaper switchers): after normal use `chezmoi status` must be empty. Remove such scripts or ignore their outputs. Test in Task 6.
5. **Thor applies chezmoi before Task 9:** no desktop file may land on Thor. Test in Task 3.

---

### Task 1: State capture and diff tooling

**Files:**
- Create: `scripts/hypr-state-dump.sh`
- Create: `scripts/hypr-state-diff.py`

**Interfaces:**
- Produces: `scripts/hypr-state-dump.sh <outdir>` writes into `<outdir>`:
  `binds.json` (`hyprctl -j binds`), `options.json` (object `{option_name: getoption-json}` for every name in `hyprctl -j descriptions`),
  `monitors.json`, `workspacerules.json`, `layers.json`, `gsettings.txt` (keys: gtk-theme icon-theme cursor-theme cursor-size color-scheme font-name), `kvantum.txt` (copy of `~/.config/Kvantum/kvantum.kvconfig`), `fonts.txt` (`fc-match monospace`, `fc-match sans`). Add window/layer rule dumps if this Hyprland's `hyprctl` exposes them.
- Produces: `scripts/hypr-state-diff.py <baseline_dir> <current_dir> [--allow FILE]`, exit 0 = no unexpected differences, exit 1 = prints each difference.
  - Binds keyed by `(modmask, key, submap)`, compared on `(dispatcher, arg)`. Before comparing, normalise `arg` by replacing `/.config/hypr/UserScripts/` with `/.config/hypr/scripts/`.
  - Allow file: one entry per line, `bind-removed <modmask> <key> <submap>` or `option <name>`. `#` comments.
  - Volatile fields ignored: monitor `activeWorkspace`, `focused`, `dpmsStatus`, layer addresses/pids.

- [ ] **Step 1: Write the self-test.** Two dumps of the unchanged session must match: `scripts/hypr-state-dump.sh /tmp/a && scripts/hypr-state-dump.sh /tmp/b && scripts/hypr-state-diff.py /tmp/a /tmp/b`, expected exit 0.
- [ ] **Step 2: Write the negative test.** `hyprctl keyword unbind SUPER,A`, dump to `/tmp/c`, `hypr-state-diff.py /tmp/a /tmp/c`, expected exit 1 listing the `SUPER A` bind. Then `hyprctl reload`.
- [ ] **Step 3: Run both. Expect failure** (scripts don't exist).
- [ ] **Step 4: Implement both scripts** per the Interfaces block.
- [ ] **Step 5: Run both tests.** Expected: exit 0, then exit 1 with exactly one bind difference. After `hyprctl reload`, a new dump matches `/tmp/a`.
- [ ] **Step 6: Commit** in `arch-config`: `git add scripts/hypr-state-*` → "Add Hyprland state capture and diff tooling".

### Task 2: Baseline capture

**Files:** none in repos. Output in `~/hypr-baseline/` (outside both repos, kept until Task 8).

- [ ] **Step 1:** Run `scripts/hypr-state-dump.sh ~/hypr-baseline/state` in the current session, with kitty, thunar and a browser open.
- [ ] **Step 2:** Screenshots into `~/hypr-baseline/shots/`, one each: full desktop with waybar, rofi drun open, swaync panel open, wlogout, overview (`SUPER+A`), hyprview (`SUPER+CTRL+Tab`), kitty window. Lock screen: the user takes a phone photo or describes it.
- [ ] **Step 3:** Save the effective file selection: `readlink -f ~/.config/waybar/config ~/.config/waybar/style.css > ~/hypr-baseline/selection.txt`, plus `/etc/sddm.conf` and `ls /usr/share/sddm/themes/simple_sddm_2`.
- [ ] **Step 4:** Verify `ls ~/hypr-baseline/state` lists every file from Task 1's Interfaces block.

### Task 3: Snapshot desktop dotfiles into chezmoi

**Files (in `~/.local/share/chezmoi`):**
- Create: `dot_config/{hypr,waybar,rofi,kitty,swaync,wlogout,quickshell,wallust,cava,btop,fastfetch,qt5ct,qt6ct,Kvantum,swappy}/…` via `chezmoi add`
- Create: `dot_config/systemd/user/…`, only `hyprpolkitagent.service.d`, `waybar.service` (mask symlink), `xdg-desktop-portal.service.d`, `graphical-session.target.wants` entries for those. **Not** `kharon*`.
- Create/Modify: `.chezmoiignore`
- Create: `Pictures/wallpapers/Dynamic-Wallpapers/Dark/Fuji-Dark.png`
- Create: `run_onchange_after_10-wallust-bootstrap.sh.tmpl`

**Interfaces:**
- Produces: host gating in `.chezmoiignore`: `{{ if ne .chezmoi.hostname "Freya" }}` block listing every desktop path above. Later tasks add paths to this block when they add files.
- Produces: bootstrap script contract: idempotent. If `~/.config/hypr/wallpaper_effects/.wallpaper_current` is missing, copy the default wallpaper there. If any wallust target is missing, run `wallust run <default wallpaper>` with the repo's wallust config. Never touches an existing wallpaper choice.

- [ ] **Step 1: Write the checks.**
  - (a) `chezmoi apply --destination "$(mktemp -d)"` with HOME-relative layout, then the bootstrap run against that destination: all wallust targets exist.
  - (b) `chezmoi diff` on Freya is empty after adding.
  - (c) `chezmoi execute-template --override-data '{"chezmoi":{"hostname":"Thor"}}' < .chezmoiignore` lists `.config/hypr`. If `--override-data` can't override `.chezmoi.hostname`, gate on a custom `.host` data value set in `.chezmoi.toml.tmpl` from the hostname, and test by overriding that.
  - (d) `chezmoi managed | grep -E 'wallust-hyprland.conf|colors-rofi|colors-waybar|qml_color|cava/config|01-Wallust|kharon|\.bak'` prints nothing.
- [ ] **Step 2:** Run the checks. Expect failure (nothing added yet).
- [ ] **Step 3:** `chezmoi add` the directories. Before adding, replace the `waybar/config` and `waybar/style.css` symlinks with real copies of their targets. Exclude from the start (`.chezmoiignore`): wallust targets, `**/*.bak*`, `hypr/LegacyConfigs`, `hypr/UserConfigs/LegacyConfigs`, `hypr/wallpaper_effects`, `hypr/v2.3.27.7`, caches. Add the host-gating block, the default wallpaper and the bootstrap script.
- [ ] **Step 4:** Run checks (a)–(d). All pass. Run `scripts/hypr-state-dump.sh /tmp/t3 && scripts/hypr-state-diff.py ~/hypr-baseline/state /tmp/t3`, expected exit 0.
- [ ] **Step 5: Commit** in `dot-chezmoi`: "Snapshot Hyprland desktop config (KooL dots, unchanged)". Don't push until the user says so.

### Task 4: Flatten Hyprland config

**Files (chezmoi source `dot_config/hypr/`):**
- Create: `hyprland.lua.tmpl` (entry: env, host monitor block, startup, general/input/decoration/animations/misc/dwindle settings; loads `keybinds.lua`, `rules.lua` with `dofile`)
- Create: `keybinds.lua` (all binds and submaps, plain `bind()` calls)
- Create: `rules.lua` (window, layer, workspace rules)
- Keep: `hypridle.conf`, `hyprlock.conf`. Delete `hyprlock-2k.conf` and `hyprlock-1080p.conf` unless `hyprlock.conf` sources them.
- Delete: `lua/`, `configs/`, `UserConfigs/` (except what Task 5 moves), `animations/`, `Monitor_Profiles/`, `monitors.conf`, `workspaces.conf`, `hl.meta.lua`, `initial-boot.sh`, `application-style.conf` if not sourced

**Interfaces:**
- Consumes: Task 1 tools, Task 2 baseline, Task 3 gating block.
- Produces: in `hyprland.lua.tmpl`, monitor and lid logic inside `{{ if eq .chezmoi.hostname "Freya" }}` (or the `.host` variable from Task 3). Thor's branch is empty until Task 9.
- Produces: allow file `~/hypr-baseline/allow.txt`, one `bind-removed` line each for the rainbow-border bind, `SUPER+CTRL+A` (AGS overview) and any weather bind. Same file is reused by Tasks 5 and 6.

- [ ] **Step 1: Write the allow file** with exactly the removed binds (from baseline `binds.json`).
- [ ] **Step 2:** Run `hypr-state-diff.py ~/hypr-baseline/state <current> --allow ~/hypr-baseline/allow.txt` against the current session. Expect exit 1: the allowed binds are still present. That proves the allow file isn't over-matching: the diff tool must report "allowed bind still present".
- [ ] **Step 3:** Write the three files with the effective values (user values override system values exactly as the current load order does). Drop the removed-feature binds. Inline helpers.
- [ ] **Step 4:** `chezmoi apply`, `hyprctl reload`, `hyprctl configerrors` empty. Dump + diff with allow file → exit 0.
- [ ] **Step 5: Lid test (Review Focus 3):** with DP-1 connected, close the lid, reopen: eDP-1 enabled again, no black screen. Unplug DP-1 with the lid open: eDP-1 stays on. Suspend/resume with the lid closed and DP-1 connected: picture on DP-1.
- [ ] **Step 6:** Delete the old directories from the chezmoi source, `chezmoi apply`, repeat Step 4.
- [ ] **Step 7: Commit** in `dot-chezmoi`: "Flatten Hyprland config into hyprland/keybinds/rules".

### Task 5: Flatten waybar, rofi, kitty and the rest

**Files (chezmoi source):**
- `dot_config/waybar/config`, `dot_config/waybar/style.css` (real files, weather module removed); delete `dot_config/hypr/waybar/`
- `dot_config/rofi/config.rasi` (theme + fonts + terminal imports inlined; wallust colour import stays an import) plus only the `.rasi` files kept scripts call; delete `dot_config/hypr/rofi/`
- `dot_config/kitty/kitty.conf` + wallust include; delete other `kitty-themes`
- `dot_config/wallust/` (move `wallust.toml` + templates out of `hypr/`), targets updated to the new paths
- `dot_config/quickshell/`: only `overview`, `qs-hyprview` and what they import
- swaync, wlogout, cava, btop, fastfetch, swappy, qt5ct, qt6ct, Kvantum: delete alternative themes/layouts
- `.chezmoiignore`: wallust target paths updated

**Interfaces:**
- Consumes: Task 4 `hyprland.lua.tmpl` (update any paths it references to waybar/rofi/wallust).
- Produces: final wallust target list, recorded at the top of `wallust.toml` as a comment and mirrored in `.chezmoiignore`.

- [ ] **Step 1: Write the wallpaper test (Review Focus 2).** Pick a second wallpaper from `~/Pictures/wallpapers`, set it via the normal wallpaper-select bind, then check: every wallust target's mtime is newer than the start of the test; waybar/rofi/kitty colours visibly change; `chezmoi status` prints nothing. Switch back to `Fuji-Dark.png`.
- [ ] **Step 2:** Run it before changes. Expect pass (old layout). Record which files changed.
- [ ] **Step 3:** Flatten per the Files list. If `waybar.service` is masked, check how waybar starts (startup entry) and keep that.
- [ ] **Step 4:** `chezmoi apply`, restart waybar the way startup does, `waybar` log has no errors, `rofi -show drun` opens. Compare against Task 2 screenshots. Dump + diff with allow file → exit 0.
- [ ] **Step 5:** Re-run the wallpaper test. Pass.
- [ ] **Step 6: Commit** in `dot-chezmoi`: "Flatten waybar, rofi, kitty and component configs".

### Task 6: Prune scripts

**Files (chezmoi source `dot_config/hypr/scripts/`):**
- Move kept scripts from `UserScripts/` to `scripts/`, delete `UserScripts/`
- Delete every script not reachable from: `keybinds.lua`, startup in `hyprland.lua.tmpl`, waybar `config`, rofi files, `hypridle.conf`, swaync/wlogout configs, or another kept script

**Interfaces:**
- Consumes: Tasks 4–5 files (update references to the new `scripts/` paths).

- [ ] **Step 1: Write the reachability check:** a one-off shell loop that (a) extracts every `hypr/scripts/<name>` and `hypr/UserScripts/<name>` reference from the consumer files above and from all kept scripts, and fails if a referenced file doesn't exist; (b) fails if a file in `scripts/` isn't referenced. Keep it in `~/hypr-baseline/check-scripts.sh` (not committed).
- [ ] **Step 2:** Run it. Expect failure on (b) (many unreferenced scripts).
- [ ] **Step 3:** Delete unreferenced scripts and removed features (RainbowBorders, Weather*, AGS bits). Remove or neutralise scripts that rewrite managed files at runtime (theme/animation/waybar-layout switchers). If a kept script must write a file, add that file to `.chezmoiignore`.
- [ ] **Step 4:** Run the check. Pass. Dump + diff with allow file → exit 0.
- [ ] **Step 5: Runtime-drift test (Review Focus 4):** use every kept bind once (screenshot, clipboard, wallpaper select, overview, hyprview, rofi menus, logout menu cancel). `chezmoi status` prints nothing.
- [ ] **Step 6: Commit** in `dot-chezmoi`: "Prune unused Hyprland scripts".

### Task 7: Ansible `desktop` role

**Files (in `~/arch-config`):**
- Create: `ansible/roles/desktop/tasks/main.yml`
- Create: `ansible/roles/desktop/defaults/main.yml` (`sddm_theme_repo: https://github.com/LinuxBeginnings/simple-sddm-2.git`, `sddm_theme_version: <commit>`, `desktop_gsettings:` map with the six values from Global Constraints)
- Delete: `ansible/roles/hyprland/`
- Modify: `ansible/setup.yml` (role `hyprland` → `desktop`, tag `desktop`)
- Modify: `ansible/vars/packages.yml` (remove `waybar-weather`, `hyprland_options`; add `qt6-svg`, `qt6-virtualkeyboard`, `qt6-multimedia-ffmpeg`, AUR `flat-remix-gtk`, `flat-remix`, `bibata-cursor-theme-bin`, `kvantum-theme-catppuccin-git`)
- Modify: `ansible/host_vars/{Thor,Freya}.yml` (remove `hyprland_option_overrides`)
- Modify: `install.sh` (remove `run_hyprland_installer` and its call), `README.md` (setup flow, role list, "Adding a new machine" example)

**Interfaces:**
- Role tasks: user in `input` group (`append: true`); `git` clone of the SDDM theme to `/usr/share/sddm/themes/simple_sddm_2` at `sddm_theme_version`; `/etc/sddm.conf.d/10-theme.conf` with `[Theme] Current=simple_sddm_2` and `[General] InputMethod=qtvirtualkeyboard`; remove `/etc/sddm.conf` if it contains nothing beyond those keys; gsettings applied as the user only when the current value differs (`changed_when` from a compare, no `community.general.dconf`).

- [ ] **Step 1:** Find `sddm_theme_version`: diff `/usr/share/sddm/themes/simple_sddm_2` against upstream history and pick the matching commit. If `theme.conf` was changed locally, record the changes and template them in the role.
- [ ] **Step 2: Write the check:** `ansible-playbook -i inventory setup.yml --limit Freya --check --diff --ask-become-pass` (user runs). Expected changes only: the four theme packages + three Qt packages installed, the `10-theme.conf` creation, `/etc/sddm.conf` removal. gsettings and `input` group report ok.
- [ ] **Step 3:** Implement the role and the edits listed above. `ansible-playbook --syntax-check` passes.
- [ ] **Step 4:** User runs the check, then the real run. Second real run reports `changed=0` for the `desktop` tag.
- [ ] **Step 5:** User moves the old theme copies out of the way (not deleting yet): `mv ~/.themes ~/.themes.old; mkdir ~/.icons.old; mv ~/.icons/{Flat-Remix-*,Bibata-Modern-Ice} ~/.icons.old/`. Log out and back in. GTK app, Qt app, cursor and SDDM greeter (on logout) match the Task 2 screenshots. Dump + diff → exit 0.
- [ ] **Step 6: Commit** in `arch-config`: "Replace Arch-Hyprland installer with desktop role".

### Task 8: Clean-install verification and cleanup (Freya)

- [ ] **Step 1: Fresh-user test.** User creates a test user (`! sudo useradd -m -G wheel,input hyprtest && sudo passwd hyprtest`). As that user: `chezmoi init --apply https://github.com/TheBigLee/dot-chezmoi` (after the user has pushed `dot-chezmoi`), log in via SDDM, check: no Hyprland config errors, waybar/rofi/kitty themed, wallust colours present, overview works.
- [ ] **Step 2:** User removes the test user (`! sudo userdel -r hyprtest`).
- [ ] **Step 3:** User deletes the leftovers: `~/Arch-Hyprland`, `~/.themes.old`, `~/.icons.old`.
- [ ] **Step 4:** Final dump + diff against baseline with the allow file → exit 0. `./lint-packages.py` passes. `chezmoi status` empty.
- [ ] **Step 5:** Ask the user before pushing either repo. Keep `~/hypr-baseline/` until Thor is done (Task 9).

### Task 9 (deferred): Thor

Run when Thor is accessible; not part of the Freya execution.

- [ ] Run `scripts/hypr-state-dump.sh ~/hypr-baseline-thor/state` on Thor's current session and take screenshots.
- [ ] Add Thor's monitor block to `hyprland.lua.tmpl` and lift Thor from the gating block in `.chezmoiignore`.
- [ ] Copy Thor's nouveau blacklist from `/etc/modprobe.d/` into the `desktop` role, gated on `inventory_hostname == 'Thor'`.
- [ ] Run Ansible (`--check` first), `chezmoi apply`, dump + diff against Thor's baseline with the allow file → exit 0.
