# pyinfra port — design

## Intent

The roadmap's last step is deciding between Ansible and pyinfra. A paper
comparison was inconclusive (see memory `pyinfra-decision`), so the user wants
a real one: port the whole setup to pyinfra, run it in the fresh-install CI,
and compare the two on the same machine state. pyinfra's draw: Python instead
of YAML + Jinja, real conditionals (secureboot status, the sddm.conf match,
gsettings, PKGBUILD versions), faster runs.

Ansible stays the tool the user runs on Freya and Thor during this work. The
decision to switch (or not) comes after the comparison, not in this project.

## Goals

- A pyinfra deploy in `pyinfra/` that reproduces everything `ansible/setup.yml`
  does: the pre_tasks and all seven roles (base, aur, services, paperless_ai,
  secureboot, desktop, chezmoi), in the same order, with the same gates.
- Layout after BacLuc/provision-machines (user choice, "as I might grow it
  later"): one directory per feature, `pyinfra/deploys/<feature>/deploy.py`,
  picked up automatically by a runner, each with an `enabled` switch.
- One source of truth for data: pyinfra reads `ansible/vars/packages.yml`, the
  role defaults (`roles/*/defaults/main.yml`) and `ansible/host_vars/<host>.yml`.
  No package or service list is copied.
- `install.sh` gets `PROVISIONER=pyinfra`; the default stays `ansible`. The
  shared bootstrap (base deps, paru, chezmoi binary, clone) runs for both.
- The CI fresh-install job runs pyinfra only (user decision, 2026-12-01): fresh
  VM, `PROVISIONER=pyinfra install.sh` twice, the second run must report zero
  changes and zero errors.
- A comparison at the end, in the PR description: lines of code per feature,
  CI run time of each tool (the last green Ansible run vs. the pyinfra run),
  what was easier or harder to express, and every place pyinfra needed custom
  code.

## Non-goals

- Removing or changing anything under `ansible/`. Ansible must keep working
  locally exactly as today (user requirement).
- Running pyinfra on Freya or Thor as part of this work. Possible via
  `PROVISIONER=pyinfra`, but not required or tested.
- BacLuc's extras: gitignored `local.py` overrides, Renovate pins, custom
  GitHub-release operations, mypy. They can come if the port is kept.
- Testing secureboot and paperless_ai for real: the CI VM has neither EFI nor
  a GPU (same as the Ansible CI today).

## Anti-goals (a failure even if CI is green)

- A different end state from Ansible. Each feature does what its role does:
  same files, contents, modes, owners, services, groups. Where pyinfra cannot
  do the same thing, the doc and the PR say so; the port never silently drops
  a step.
- Data drift: a value written in Python that also exists in the Ansible YAML.
- CI-only special cases inside features. As with Ansible, differences for CI
  come only from `host_vars/ci.yml` (`secureboot_enabled: false`).
- Writing a sudoers file without validating it first. A broken sudoers file
  locks the user out of sudo. Ansible validates with `visudo -cf`; the pyinfra
  port must too (custom operation if needed).
- Secureboot code that could run on real hardware unreviewed: it is untested
  by CI, so the PR must flag it, and it must keep the Ansible role's guards
  (enroll only in Setup Mode, `--microsoft`, sign only unsigned UKIs).

## Constraints

- pyinfra 3.x, pinned with `uv` (`pyinfra/pyproject.toml` + `uv.lock`).
  `uv` comes from the Arch `extra` repo. `install.sh` installs it only on the
  pyinfra path.
- Runs locally against the machine itself (`@local` connector), as the user,
  with sudo for root steps. The CI user has NOPASSWD sudo.
- Same CI VM harness as today (`ci/`): official Arch cloud image, QEMU/KVM,
  repos frozen between runs, upgrade + reboot before run 1.
- The pre_task `pacman -Syu` runs on every run (user decision, 2026-11-29).
- Feature order matters: system prep (multilib, assert, upgrade) → base → aur
  → services → paperless_ai → secureboot → desktop → chezmoi.

## Approaches considered

- A. One module per role (`pyinfra/tasks/<role>.py`) called in order from a
  single `deploy.py`. Smallest and maps one to one to the roles.
- **B. BacLuc layout (chosen, 2026-12-01):** `deploys/<feature>/deploy.py`,
  auto-included by a runner, per-feature `enabled` switch. More structure than
  seven roles need today, but the user expects to grow it.

## Design

### Layout

```
pyinfra/
  pyproject.toml, uv.lock
  inventory.py          # one @local host; data for /etc/hostname
  run.py                # includes enabled deploys in order
  group_data/all.py     # loads the Ansible YAML (see Data)
  lib/                  # shared helpers and custom operations
  deploys/
    00_system/deploy.py      # multilib, multilib assert, pacman -Syu
    10_base/deploy.py
    20_aur/deploy.py
    30_services/deploy.py
    40_paperless_ai/deploy.py
    50_secureboot/deploy.py
    60_desktop/deploy.py
    70_chezmoi/deploy.py
  tests/                # pytest
```

- Order comes from the numeric prefix (my call: visible in `ls`, no separate
  order list to keep in sync).
- Each deploy has an `enabled` switch. Defaults: all on, except
  `paperless_ai` (follows `paperless_ai_enabled`, default false) and
  `secureboot` (follows `secureboot_enabled`, default true), the same names
  and defaults Ansible uses, read from host data.

### Data

- `group_data/all.py` loads `ansible/vars/packages.yml` and every
  `ansible/roles/*/defaults/main.yml`; the host's data is
  `ansible/host_vars/<hostname>.yml`. Merge rule: Ansible's precedence for
  these files, lowest first: role defaults, host_vars, then the play's
  `vars_files` (`vars/packages.yml` wins over host_vars). Top-level keys
  replace, no deep merge. Today no key appears in more than one file; the
  `extra_*` lists are added by the features, as the roles do.
- A pytest checks, for Freya, Thor and ci, that the data pyinfra sees equals
  what Ansible resolves for the variables the features use.

### Features

Each feature does what its role does. Notable mappings the builder must keep:

- base: package install (`pacman_packages + extra_pacman_packages`),
  hostname, `/etc/hosts` 127.0.1.1 line, timezone (`/etc/localtime` link, as
  `timedatectl` does), locale.conf, locale.gen + `locale-gen` (not counted as
  a change, as in Ansible), sudoers `10-wheel` and the NOPASSWD comment-out
  (both validated), pkglist hook removal, makepkg `no-debug.conf`, zsh shell,
  docker group, docker `daemon.json`, `/etc/sddm.conf.d`, zellij plugin
  download, SDDM autologin.
- aur: paru present check; leftover sudo rule removal; temporary NOPASSWD
  pacman rule (validated, not counted as a change, always removed, also on
  failure); `paru -S --needed` counted as a change only when it installs;
  PKGBUILD clone + build only when the version differs.
- services: system enable + start, disable + stop, user services
  (`--user`, as the user).
- paperless_ai: ollama packages, nft ruleset (validated with `nft -c -f`),
  local-guard unit, restarts only when their files changed, drop-in, unit.
- secureboot: status JSON, create/enroll only in Setup Mode, chattr on
  efivars, sign only unsigned UKIs, verify, reminder.
- desktop: input group, SDDM theme git checkout at the pinned commit,
  root-owned recursively, `/etc/sddm.conf.d`, `10-theme.conf`, remove
  `/etc/sddm.conf` only on the exact installer content, gsettings only when
  different.
- chezmoi: `chezmoi init --apply` only when the source dir is missing.

### Running it

- `install.sh`: `PROVISIONER=ansible` (default) runs `run_ansible` as today.
  `PROVISIONER=pyinfra` installs `uv` and runs pyinfra through
  `uv run --project pyinfra`. Any other value fails with a message.
- `ci/fresh-install.sh` and the workflow set `PROVISIONER=pyinfra`.
- An idempotence check like `ci/assert-idempotent.sh`, for pyinfra's
  summary: the second run must show zero changed operations and zero errors,
  and name the operations that changed if not.

### CI

- Quick job: keeps the Ansible syntax check and script tests (Ansible is still
  used locally), adds `ruff check`, `ruff format --check` and `pytest` for
  `pyinfra/`.
- Fresh-install job: pyinfra only, otherwise unchanged (same VM, freeze,
  in-VM checks, multilib test).

## Left to the builder

- The exact pyinfra version and how sudo is configured (`_sudo`, password
  handling for non-NOPASSWD hosts).
- How the runner includes deploys (`local.include` or imports) and where the
  `enabled` switch lives.
- Custom operations (validated file write, gsettings, PKGBUILD build, paru)
  and their names.
- How pyinfra's change summary is parsed.
- Whether `scripts/test-multilib-check.sh` gets a pyinfra twin or the
  multilib assert is tested with pytest.
