# pyinfra Port Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Port the whole Ansible setup (`ansible/setup.yml`: pre_tasks + 7 roles) to a pyinfra deploy in `pyinfra/`, run it in the fresh-install CI instead of Ansible, and keep Ansible fully usable locally.

**Architecture:** BacLuc-style layout: `pyinfra/deploys/NN_<feature>/deploy.py`, included in numeric order by `pyinfra/run.py`, each gated by an `enabled` switch. Host data is loaded from the existing Ansible YAML (no copies). Everything whose result depends on earlier steps is decided at execution time inside custom operations in `pyinfra/lib/ops.py`. `install.sh` gains `PROVISIONER=pyinfra`; CI sets it.

**Tech Stack:** pyinfra 3.11.2 (pinned with uv), Python 3, pytest, ruff, bash, existing QEMU CI harness in `ci/`.

**Spec:** `docs/superpowers/specs/2026-12-01-pyinfra-port-design.md`

## Global Constraints

- Nothing under `ansible/` changes. `install.sh` default stays `PROVISIONER=ansible` with today's behaviour.
- No value that exists in the Ansible YAML is written again in Python.
- Same end state as each Ansible role: files, contents, modes, owners, services, groups. A step pyinfra cannot reproduce is listed in the PR, never dropped silently.
- Every sudoers file write is validated with `visudo -cf` before it replaces the target; the nft ruleset with `nft -c -f`.
- CI differences come only from `ansible/host_vars/ci.yml` (`secureboot_enabled: false`).
- Feature order: `00_system`, `10_base`, `20_aur`, `30_services`, `40_paperless_ai`, `50_secureboot`, `60_desktop`, `70_chezmoi`.
- Enabled switch per feature: `<name>_enabled` from host data; default true, except `paperless_ai` (default false). `secureboot_enabled` keeps Ansible's default true.
- pyinfra runs as the user against `@local`; root steps use `_sudo=True`. Run with `-y`.
- Second run: the pyinfra results table's `Grand total` row must show `-` for Success (= changed) and Error.
- Never `host.get_fact(...)` at a deploy file's top level for state that an earlier operation changes: top-level code runs before any operation (verified: a `File` fact read at top level returned `None` for a file created by the preceding op). Put such checks inside `@operation()` bodies or `python.call`, which run at execution time.
- Commits: branch `pyinfra-port`, `git commit -s`, GPG-signed, message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Stage by explicit path. Never commit `docs/`. Never push without asking the user.
- Local testing: only the unprivileged QEMU VM (`ci/start-vm.sh`). Never a privileged container. Never `sudo` on the user's machine (the user runs sudo themselves).

## Review Focus

1. Fresh machine, state created mid-run (paru, cloned PKGBUILD dir, gsettings, `/etc/sddm.conf.d`): every check must see the state at execution time; a first run on a clean VM must not fail or skip a step. Pinned by the VM runs in Tasks 3–6 and the CI run.
2. AUR install fails (paru exits non-zero): the temporary NOPASSWD rule must still be removed and the run must fail. Test in Task 2 (`test_aur_script_removes_rule_on_failure`).
3. A sudoers content that `visudo` rejects: the target file must stay untouched. Test in Task 2 (`test_validated_write_keeps_target_on_invalid`).
4. A hostname with no `ansible/host_vars/<hostname>.yml`: fail with a message naming the known hosts, not a KeyError deep in a feature. Test in Task 1 (`test_unknown_host_names_known_hosts`).
5. Host without NOPASSWD sudo running `PROVISIONER=pyinfra`: pyinfra must be called with `--use-sudo-password`, as Ansible gets `--ask-become-pass`. Test in Task 7.

---

## File Structure

```
pyinfra/
  pyproject.toml          # pyinfra==3.11.2; dev: pytest, ruff
  uv.lock
  inventory.py            # hosts = ["@local"]
  group_data/all.py       # host data from the Ansible YAML (lib.data)
  run.py                  # includes enabled deploys in order (lib.features)
  lib/__init__.py
  lib/data.py             # load_host_data
  lib/features.py         # enabled_features
  lib/ops.py              # custom operations + pure helpers they use
  deploys/NN_<feature>/deploy.py
  tests/test_data.py, test_features.py, test_ops.py, dump_vars.yml
ci/assert-pyinfra-idempotent.sh
ci/sync-repo.sh           # copy the checkout into the VM (from fresh-install.sh)
scripts/test-assert-pyinfra-idempotent.sh
```

---

### Task 1: Scaffold, data, feature selection, idempotence check

**Files:**
- Create: `pyinfra/pyproject.toml`, `pyinfra/uv.lock`, `pyinfra/inventory.py`, `pyinfra/group_data/all.py`, `pyinfra/run.py`, `pyinfra/lib/{__init__,data,features}.py`, `pyinfra/tests/{test_data,test_features}.py`, `pyinfra/tests/dump_vars.yml`, `ci/assert-pyinfra-idempotent.sh`, `scripts/test-assert-pyinfra-idempotent.sh`
- Modify: `.github/workflows/fresh-install.yml` (checks job), `.gitignore` (`pyinfra/.venv/`, `__pycache__/`)

**Interfaces:**
- Produces:
  - `lib.data.load_host_data(hostname: str, ansible_dir: Path) -> dict[str, Any]`. Merge, lowest first: every `roles/*/defaults/main.yml`, `host_vars/<hostname>.yml`, `vars/packages.yml`. Top-level keys replace. Unknown hostname → `ValueError` whose message lists the known hosts. Adds `hostname_key: <hostname>`.
  - `lib.features.enabled_features(deploys_dir: Path, data: Mapping[str, Any]) -> list[Path]`: `deploy.py` paths of `NN_<name>` dirs, sorted by name, kept when `data.get(f"{name}_enabled", DEFAULTS.get(name, True))`, `DEFAULTS = {"paperless_ai": False}`. Env `PYINFRA_FEATURES=10_base,30_services` (comma list of dir names) restricts further; unknown names → `ValueError`.
  - `run.py`: `for p in enabled_features(...): local.include(str(p))`.
  - `group_data/all.py`: module globals = `load_host_data(Path("/etc/hostname").read_text().strip(), <repo>/ansible)`.
  - `ci/assert-pyinfra-idempotent.sh <log>`: exit 0 only if the log has exactly one `Grand total` row with Success `-` and Error `-`; otherwise prints the op rows whose Success or Error is not `-`. Strips ANSI escapes first.
  - Run command used everywhere: `cd pyinfra && uv run pyinfra -y inventory.py run.py`.

- [ ] **Step 1: Create branch** `git switch -c pyinfra-port main`.
- [ ] **Step 2: Write failing tests**
  - `test_data.py`:
    - `test_matches_ansible[Freya|Thor|ci]`: for each host, every key `load_host_data` returns except `hostname_key` equals the value from `ansible-playbook -i ../ansible/inventory tests/dump_vars.yml --limit <host>` (the playbook: `hosts: all`, `gather_facts: false`, `connection: local`, `vars_files: ../../ansible/vars/packages.yml`, one `debug` per key printing `{{ <key> | to_json }}` for the keys of `vars/packages.yml` and the host's `host_vars`). Role-default keys are checked against the defaults files directly.
    - `test_unknown_host_names_known_hosts`: `pytest.raises(ValueError, match="Freya.*Thor.*ci|ci.*Freya.*Thor")` for `"nope"`.
    - `test_host_vars_beat_role_defaults` with a tmp ansible dir where both set `x`.
    - `test_vars_files_beat_host_vars` with a tmp dir where both set `x`.
  - `test_features.py`: `test_order_and_defaults` (tmp dirs `00_system`, `40_paperless_ai`, `50_secureboot` → `paperless_ai` dropped by default, others kept in order); `test_switch_off` (`secureboot_enabled: False` drops it); `test_env_filter` and `test_env_filter_unknown_raises`.
  - `scripts/test-assert-pyinfra-idempotent.sh`: fixtures for clean (`Grand total   40   -   -   40` → exit 0), changed (one op row with Success `1` → exit 1, prints that row), error, missing total row, two total rows, ANSI-coloured clean table → exit 0.
- [ ] **Step 3: Run and see them fail** `cd pyinfra && uv run pytest -q` → import errors; `scripts/test-assert-pyinfra-idempotent.sh` → FAIL (script missing).
- [ ] **Step 4: Implement** the files above. `pyproject.toml`: `pyinfra==3.11.2`, dependency group `dev = ["pytest", "ruff"]`, `[tool.ruff] line-length = 100`. Generate `uv.lock` with `uv lock`.
- [ ] **Step 5: Run** `uv run pytest -q` → all pass; `uv run ruff check . && uv run ruff format --check .` → clean; `scripts/test-assert-pyinfra-idempotent.sh` → all PASS. Empty deploy run: create no deploys yet, so `PYINFRA_FEATURES` is not set and `run.py` includes nothing; `uv run pyinfra -y --dry inventory.py run.py` exits 0.
- [ ] **Step 6: CI quick job** — add to `checks`: install uv (`astral-sh/setup-uv` pinned by SHA with version comment), `cd pyinfra && uv run ruff check . && uv run ruff format --check . && uv run pytest -q`, and `scripts/test-assert-pyinfra-idempotent.sh`. Run actionlint (`docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:latest`) → clean.
- [ ] **Step 7: Commit** `pyinfra: scaffold, data from the Ansible YAML, feature selection`.

### Task 2: Custom operations library

**Files:**
- Create: `pyinfra/lib/ops.py`, `pyinfra/tests/test_ops.py`

**Interfaces:**
- Produces (pure helpers, unit-tested by executing their shell output in a tmp dir):
  - `validated_write_script(dest: str, content: str, mode: str, owner: str, group: str, validate: str | None) -> str`: shell that base64-decodes `content` to a temp file next to `dest`, runs `validate` with `%s` replaced by the temp path, then `install -m mode -o owner -g group` over `dest`; on validation failure removes the temp file, leaves `dest` untouched, exits non-zero.
  - `enable_multilib(text: str) -> str` (same regex as setup.yml: `^#(\[multilib\])\n#(Include = /etc/pacman.d/mirrorlist)` → uncommented), `comment_out_nopasswd(text: str) -> str` (`^%wheel ALL=\(ALL:ALL\) NOPASSWD: ALL` → `# %wheel ALL=(ALL:ALL) NOPASSWD: ALL`), `is_installer_sddm_conf(text: str) -> bool` (non-empty stripped lines equal `['[Theme]', 'Current=simple_sddm_2', '[General]', 'InputMethod=qtvirtualkeyboard']`), `srcinfo_version(srcinfo: str) -> str` (`pkgver-pkgrel`), `unsigned_ukis(verify_output: str) -> list[str]` (lines `^\S+ /efi/EFI/Linux/\S+\.efi is not signed`).
  - `aur_script(user: str, packages: list[str], rule_path: str, paru: str = "paru") -> str`: as root: write `"{user} ALL=(root) NOPASSWD: /usr/bin/pacman\n"` to `rule_path` via `validated_write_script(..., "0440", "root", "root", "/usr/bin/visudo -cf %s")`, `trap 'rm -f rule_path' EXIT`, then `sudo -u user -H paru -S --needed --noconfirm <packages>` (quoted). Exit code is paru's.
  - `pkgbuild_script(user: str, build_dir: str, rule_path: str) -> str`: same rule + trap, then `sudo -u user -H sh -c 'cd build_dir && makepkg -si --noconfirm --needed --cleanbuild'`.
- Produces (operations, `@operation()` from `pyinfra.api`; all decide at execution time):
  - `validated_file(path, content, mode, validate=None, owner="root", group="root")` — noop when `Sha256File` of `path` equals sha256 of `content` and owner/mode match; else yields `validated_write_script`.
  - `edit_file(path, transform: Callable[[str], str], validate=None)` — reads `FileContents` (sudo), noop when `transform(old) == old`; else validated write keeping the file's current mode/owner.
  - `absent_if(path, predicate: Callable[[str], bool])` — removes `path` only when it exists and `predicate(contents)`.
  - `system_upgrade()` — `Command` fact `pacman -Sy --noconfirm >/dev/null && pacman -Qu || true` (sudo); noop when empty; else yields `pacman -Su --noconfirm`.
  - `locale_generated(locale: str)` — noop when the normalised name (`en_US.utf8`) is in `Locales`; else `locale-gen`.
  - `aur_packages(user, packages, rule_path="/etc/sudoers.d/99-ansible-aur")` — missing = packages not in `PacmanPackages`; noop when none; else yields `aur_script`.
  - `pkgbuild_package(user, name, build_dir, rule_path=...)` — noop when `srcinfo_version(makepkg --printsrcinfo)` (run as user in `build_dir`) equals the installed version; else `pkgbuild_script`.
  - `git_pinned(src, dest, commit)` — noop when `git -C dest rev-parse HEAD == commit`; else clone if missing, `fetch` + `checkout --detach commit`.
  - `owned_by_root_recursive(path)` — noop when `find path ! -user root -o ! -group root` prints nothing; else `chown -R root:root path` (Ansible `recurse: true` checks every file; pyinfra's `files.directory(recursive=True)` only the top dir).
  - `gsetting(schema, key, value)` — noop when `gsettings get` equals `value`; else `gsettings set`.
  - `command_unless_exists(path, command)` — noop when `path` exists.
- [ ] **Step 1: Write failing tests** in `test_ops.py` (run the scripts with `bash` in `tmp_path`, `owner`/`group` = current user, `validate` replaced by `true`/`false` or a stub):
  - `test_validated_write_installs_on_valid`, `test_validated_write_keeps_target_on_invalid` (target keeps old content, exit != 0, no temp file left).
  - `test_aur_script_removes_rule_on_failure` (stub `paru` exits 1 → rule file gone, script exits 1), `test_aur_script_removes_rule_on_success`, `test_aur_script_quotes_packages` (package `a b` reaches paru as one argument). Stub `sudo` on `PATH` that drops `-u <user> -H` and execs the rest.
  - `test_enable_multilib`, `test_enable_multilib_idempotent`, `test_comment_out_nopasswd`, `test_is_installer_sddm_conf` (exact, extra key → False, blank lines/whitespace → True), `test_srcinfo_version`, `test_unsigned_ukis` (sample: `✗ /efi/EFI/Linux/arch-linux.efi is not signed`, `✓ /efi/EFI/BOOT/BOOTX64.EFI is signed`).
- [ ] **Step 2: Run** `uv run pytest -q tests/test_ops.py` → FAIL (import).
- [ ] **Step 3: Implement** `lib/ops.py`.
- [ ] **Step 4: Run** `uv run pytest -q && uv run ruff check . && uv run ruff format --check .` → all pass.
- [ ] **Step 5: Commit** `pyinfra: custom operations for validated writes and run-time checks`.

### Local VM loop (Tasks 3–6)

Before Task 3: extract the copy step from `ci/fresh-install.sh` into `ci/sync-repo.sh` (same tar-over-`vm-exec.sh` copy of tracked + untracked-not-ignored files and `.git` into `~/arch-config`), make `fresh-install.sh` call it, and run `scripts/test-install-sh.sh` (unchanged result). Commit with Task 3.

Each of Tasks 3–6 is verified in one long-lived local VM:
```
ci/start-vm.sh                                  # once
ci/sync-repo.sh
ci/vm-exec.sh 'sudo pacman -S --needed --noconfirm uv && cd ~/arch-config/pyinfra && PYINFRA_FEATURES=<list> uv run pyinfra -y inventory.py run.py' | tee ci-logs/tN-run1.log
ci/vm-exec.sh 'sudo ~/arch-config/ci/freeze-repos.sh'   # once, after the first run
ci/vm-exec.sh '<same run>' | tee ci-logs/tN-run2.log
ci/assert-pyinfra-idempotent.sh ci-logs/tN-run2.log
```
Expected: run 1 exits 0; assert exits 0. `<list>` is all features done so far. Then the task's spot checks. Stop the VM with `ci/stop-vm.sh` after Task 6.

### Task 3: `00_system` and `10_base`

**Files:** Create `pyinfra/deploys/00_system/deploy.py`, `pyinfra/deploys/10_base/deploy.py`; create `ci/sync-repo.sh`; modify `ci/fresh-install.sh`; test `pyinfra/tests/test_ops.py` (multilib assert).

**Interfaces:** Consumes Task 2 ops. Produces `lib.ops.assert_multilib(repo_list: str) -> None` (raises `RuntimeError("multilib repository is not enabled in /etc/pacman.conf")` when `multilib` is not a line), called through `python.call` with `pacman-conf --repo-list` output read at execution time.

- [ ] **Step 1: Failing test** `test_assert_multilib` (`"core\nextra\nmultilib\n"` passes, `"core\nextra\n"` raises with that message). Run → FAIL.
- [ ] **Step 2: Implement `00_system`:** `edit_file("/etc/pacman.conf", enable_multilib, validate="pacman-conf --config %s --repo-list")`, multilib assert, `system_upgrade()`.
- [ ] **Step 3: Implement `10_base`** mirroring `roles/base/tasks/main.yml` in order:
  - `pacman.packages(pacman_packages + extra_pacman_packages)`
  - `server.hostname(hostname)`
  - `files.line("/etc/hosts", r"^127\.0\.1\.1", replace=f"127.0.1.1\t{hostname}")`
  - `files.link("/etc/localtime", f"/usr/share/zoneinfo/{timezone}")`
  - `validated_file("/etc/locale.conf", f"LANG={locale}\n", "0644")`
  - `files.line("/etc/locale.gen", f"^#?{re.escape(locale)}", replace=f"{locale} UTF-8")` + `locale_generated(locale)`
  - `validated_file("/etc/sudoers.d/10-wheel", "%wheel ALL=(ALL:ALL) ALL\n", "0440", validate="/usr/bin/visudo -cf %s")`, then `edit_file("/etc/sudoers", comment_out_nopasswd, validate="/usr/bin/visudo -cf %s")`
  - `files.file("/etc/pacman.d/hooks/pkglist.hook", present=False)`
  - `validated_file("/etc/makepkg.conf.d/no-debug.conf", <same 3 lines as the role, header "# Managed by pyinfra (base)">, "0644")`
  - `server.user(user, shell="/usr/bin/zsh")`, `server.user(user, groups=["docker"], append=True)`
  - `files.directory("/etc/docker", mode="0755")`, `validated_file("/etc/docker/daemon.json", <role content>, "0644")`
  - `files.directory("/etc/sddm.conf.d", mode="0755")`
  - user dir `~/.config/zellij/plugins` and `files.download(<role URL with zellij_autolock_version>, …, mode="0644")` without sudo
  - `validated_file("/etc/sddm.conf.d/autologin.conf", <role content>, "0644")`
  - `user` and `home` come from the `User`/`Home` facts (unchanged by the run, so top-level is fine). All root ops `_sudo=True`.
  - **Header wording is the only content difference allowed**, and only where the Ansible content itself says "Managed by Ansible"; note each one in the PR.
- [ ] **Step 4: VM loop** with `PYINFRA_FEATURES=00_system,10_base` → run 1 ok, run 2 assert ok. Spot checks: `cat /etc/hostname` = `ci`; `stat -c '%a %U' /etc/sudoers.d/10-wheel` = `440 root`; `sudo visudo -c` ok; `getent group docker` lists `ci`; `locale -a | grep en_US.utf8`.
- [ ] **Step 5: Commit** `pyinfra: system prep and base` (+ `ci/sync-repo.sh`, `ci/fresh-install.sh`).

### Task 4: `20_aur` and `30_services`

**Files:** Create `pyinfra/deploys/20_aur/deploy.py`, `pyinfra/deploys/30_services/deploy.py`.

- [ ] **Step 1: `20_aur`:**
  - `server.shell("command -v paru")` is not idempotent-safe. Instead, `python.call` that raises `RuntimeError("paru is not installed (install.sh installs it)")` when `which paru` fails at execution time.
  - `files.file(rule_path, present=False, _sudo=True)` (leftover removal).
  - `aur_packages(user, aur_packages + extra_aur_packages, _sudo=True)` when the list is non-empty.
  - For each `pkgbuild_packages` item: `git.repo(src=item.repo, dest=f"{home}/.cache/arch-config/pkgbuilds/{name}", branch=item.get("version"))` as user, then `pkgbuild_package(user, name, build_dir, _sudo=True)`.
- [ ] **Step 2: `30_services`:** `systemd.service(s, running=True, enabled=True, _sudo=True)` for `systemd_services_enable + extra_services_enable`; `running=False, enabled=False` for `systemd_services_disable`; `user_mode=True` (no sudo) for `systemd_user_services_enable`.
- [ ] **Step 3: VM loop** with `00_system,10_base,20_aur,30_services`. Spot checks: `pacman -Q kharon`; `test ! -e /etc/sudoers.d/99-ansible-aur`; `systemctl is-enabled docker sddm`; `systemctl --user is-enabled pipewire`.
- [ ] **Step 4: Failure check:** in the VM, `PYINFRA_FEATURES=20_aur` with a nonexistent AUR package injected via a temporary edit of the VM copy of `vars/packages.yml` → run exits non-zero, `/etc/sudoers.d/99-ansible-aur` absent. Re-sync to undo.
- [ ] **Step 5: Commit** `pyinfra: AUR packages and services`.

### Task 5: `40_paperless_ai` and `50_secureboot` (not run in CI)

**Files:** Create `pyinfra/deploys/40_paperless_ai/deploy.py`, `pyinfra/deploys/50_secureboot/deploy.py`; test `pyinfra/tests/test_ops.py`.

- [ ] **Step 1: Failing test** `test_nft_ruleset_text`: `nft_ruleset(ports=[3000, 11434]) -> str` returns exactly the role's ruleset with `tcp dport { 3000, 11434 }` and header `# Managed by pyinfra (paperless_ai).` Run → FAIL. Implement in `lib/ops.py` → PASS.
- [ ] **Step 2: `40_paperless_ai`** mirroring the role:
  - Install `ollama ollama-cuda nftables`.
  - `validated_file` for the ruleset with `validate="/usr/bin/nft -c -f %s"`.
  - The unit, drop-in and paperless-ai unit as `validated_file` with the role's exact content (image from `paperless_ai_image`).
  - `systemd.service(..., enabled=True, running=True, daemon_reload=True)` for each service, plus `systemd.service(..., restarted=True, _if=any_changed(<its file ops>))` to restart only when its files changed.
- [ ] **Step 3: `50_secureboot`:** install `sbctl`, then one `@operation` `secureboot_enroll_and_sign()` in `lib/ops.py`:
  - Read `sbctl status --json` at execution time.
  - Only if `setup_mode`: `sbctl create-keys` when `/var/lib/sbctl/keys/db/db.key` is missing, `chattr -i` on `KEK-*`/`db-*` efivars (errors ignored), `sbctl enroll-keys --microsoft`.
  - `sbctl sign --save` for each of `unsigned_ukis(sbctl verify)`.
  - Then `python.call` that runs `sbctl verify` (must succeed) and prints the enable-Secure-Boot reminder when `secure_boot` is false.
  - Top-of-file comment: "Untested by CI (no EFI in the VM). Review before running on hardware."
- [ ] **Step 4: Checks:** `uv run pytest -q`, ruff clean. VM, full run (no filter): the log shows no operations from either feature (switched off for ci). VM, dry run only: set `paperless_ai_enabled: true` in the VM copy of `host_vars/ci.yml`, run `PYINFRA_FEATURES=40_paperless_ai uv run pyinfra --dry inventory.py run.py` → exits 0 and lists the expected ops; then `ci/sync-repo.sh` to undo.
- [ ] **Step 5: Commit** `pyinfra: paperless-ai and Secure Boot (not run in CI)`.

### Task 6: `60_desktop` and `70_chezmoi`

**Files:** Create `pyinfra/deploys/60_desktop/deploy.py`, `pyinfra/deploys/70_chezmoi/deploy.py`.

- [ ] **Step 1: `60_desktop`:**
  - `server.user(user, groups=["input"], append=True)`.
  - `git_pinned(sddm_theme_repo, "/usr/share/sddm/themes/simple_sddm_2", sddm_theme_version)` and `owned_by_root_recursive` on that dir.
  - `files.directory("/etc/sddm.conf.d")`, `validated_file("/etc/sddm.conf.d/10-theme.conf", <role content>, "0644")`.
  - `absent_if("/etc/sddm.conf", is_installer_sddm_conf)`.
  - `gsetting("org.gnome.desktop.interface", k, v)` for each `desktop_gsettings` item, as user.
- [ ] **Step 2: `70_chezmoi`:** `command_unless_exists(f"{home}/.local/share/chezmoi", f"chezmoi init --apply {chezmoi_repo}")` as user.
- [ ] **Step 3: VM loop** with all features (unset `PYINFRA_FEATURES`). Spot checks:
  - `git -C /usr/share/sddm/themes/simple_sddm_2 rev-parse HEAD` = `b26240ab69d1e3e7cafeca217983960cb92b991f`
  - `find /usr/share/sddm/themes/simple_sddm_2 ! -user root | wc -l` = 0
  - `gsettings get org.gnome.desktop.interface cursor-size` = `24`
  - `test -d ~/.local/share/chezmoi`
- [ ] **Step 4: Stop VM** `ci/stop-vm.sh`.
- [ ] **Step 5: Commit** `pyinfra: desktop and chezmoi`.

### Task 7: `install.sh` `PROVISIONER` switch

**Files:** Modify `install.sh`, `scripts/test-install-sh.sh`.

**Interfaces:** Produces `run_pyinfra()`:
- Installs `uv` with `sudo pacman -S --needed --noconfirm uv`.
- Runs `cd "$CONFIG_DIR/pyinfra" && uv run pyinfra -y inventory.py run.py`, adding `--use-sudo-password` unless `sudo -kn true` succeeds.

`main` calls `run_ansible` when `PROVISIONER` is unset or `ansible`, `run_pyinfra` when `pyinfra`, otherwise `error "Unknown PROVISIONER: <value> (use ansible or pyinfra)"` and exit 1, before any bootstrap step.

- [ ] **Step 1: Failing tests** (add `uv` stub):
  - `PROVISIONER=pyinfra` with NOPASSWD → log has `uv run pyinfra -y inventory.py run.py` and no `--use-sudo-password`.
  - The same with password sudo → `--use-sudo-password`.
  - `PROVISIONER=bogus main` → exit 1, message, no `pacman`/`git`/`uv` lines in the log.
  - Unset → `ansible-playbook` as today.

  Run → new cases FAIL.
- [ ] **Step 2: Implement.** Run `scripts/test-install-sh.sh` → all PASS (old 6 + new 4).
- [ ] **Step 3: Commit** `install.sh: PROVISIONER=pyinfra runs the pyinfra deploy`.

### Task 8: CI runs pyinfra; README

**Files:** Modify `ci/fresh-install.sh`, `.github/workflows/fresh-install.yml`, `README.md`.

- [ ] **Step 1:** `fresh-install.sh`:
  - Run `PROVISIONER=pyinfra CONFIG_PULL=0 ./arch-config/install.sh` for both runs.
  - Check run 2 with `ci/assert-pyinfra-idempotent.sh`.
  - Keep `check-vm.sh`, freeze and the in-VM multilib test as they are (the bootstrap still installs Ansible).
- [ ] **Step 2:** Workflow job name becomes `Fresh install in an Arch VM (pyinfra)`. Run actionlint → clean.
- [ ] **Step 3:** Local full run: `ci/fresh-install.sh` → run 2 assert PASS (about 40 min, run in the background with `timeout 9000`).
- [ ] **Step 4:** README:
  - New section "pyinfra (experimental)": layout, `PROVISIONER=pyinfra ./install.sh`, the `PYINFRA_FEATURES` filter, and that data comes from `ansible/`.
  - The CI section now says CI runs pyinfra and Ansible is checked by syntax only.
  - Add `pyinfra/` to the structure tree.
- [ ] **Step 5: Commit** `ci: run the fresh-install test with pyinfra`.

### Task 9: Comparison and PR text

**Files:** none committed (the comparison goes in the PR description; draft in the scratchpad).

- [ ] **Step 1:** Collect:
  - lines per feature (`wc -l` of each `deploy.py` + its share of `lib/ops.py`) against each role's `tasks/main.yml` + defaults
  - run 1 and run 2 durations from the last green Ansible CI run 46624258518 and the pyinfra run
  - every custom op, with why the built-in did not fit
  - content differences (header wording)
  - the untested features (paperless_ai, secureboot)
- [ ] **Step 2:** Write the PR description draft. Ask the user before pushing and opening the PR.
- [ ] **Optional, user-run:** equivalence on Freya: `cd pyinfra && uv run pyinfra --dry --use-sudo-password inventory.py run.py` should propose few or no changes on an Ansible-built machine; every proposed change is a difference to explain.
