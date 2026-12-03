"""Custom operations and the pure helpers behind them.

Everything that depends on state an earlier operation may change is decided
inside an @operation body, which pyinfra runs at execution time. Code at the
top level of a deploy file runs before any operation, so it would see the
machine as it was before the run.
"""

import base64
import hashlib
import json
import re
import shlex
from collections.abc import Callable

from pyinfra import host
from pyinfra.api import operation
from pyinfra.api.exceptions import OperationError
from pyinfra.facts.pacman import PacmanPackages
from pyinfra.facts.server import Command, Locales

from lib.t3_https import tailscale_serve_off_commands

VISUDO = "/usr/bin/visudo -cf %s"
AUR_RULE = "/etc/sudoers.d/99-ansible-aur"

# ---------------------------------------------------------------- helpers


def validated_write_script(
    dest: str, content: str, mode: str, owner: str, group: str, validate: str | None
) -> str:
    """Shell that writes ``content`` to a temp file next to ``dest``, runs
    ``validate`` on it (``%s`` = temp path) and only then renames it over
    ``dest``. On a failed check ``dest`` is untouched and the script fails.
    Runs in a subshell, so its trap does not replace a caller's trap."""
    q = shlex.quote
    payload = base64.b64encode(content.encode()).decode()
    directory, name = dest.rsplit("/", 1)
    lines = [
        "(",
        "set -eu",
        f'tmp="$(mktemp {q(f"{directory}/.{name}.XXXXXX")})"',
        "trap 'rm -f \"$tmp\"' EXIT",
        f'printf %s {q(payload)} | base64 -d > "$tmp"',
    ]
    if validate:
        lines.append(validate.replace("%s", '"$tmp"'))
    # Rename within the same directory: the target is replaced atomically and
    # never missing (install(1) unlinks it first; a crash then would leave no
    # /etc/sudoers at all).
    lines += [
        f'chown {q(f"{owner}:{group}")} "$tmp"',
        f'chmod {q(mode)} "$tmp"',
        f'mv -f "$tmp" {q(dest)}',
        ")",
    ]
    return "\n".join(lines)


def _with_temp_pacman_rule(
    user: str, rule_path: str, owner: str, group: str, validate: str | None, command: str
) -> str:
    """Root shell: grant ``user`` passwordless pacman via ``rule_path`` while
    ``command`` runs, and remove the rule on any exit (success or failure).
    makepkg and paru call sudo pacman themselves and have no terminal here."""
    rule = f"{user} ALL=(root) NOPASSWD: /usr/bin/pacman\n"
    return "\n".join(
        [
            "set -eu",
            f"trap {shlex.quote(f'rm -f {shlex.quote(rule_path)}')} EXIT",
            validated_write_script(rule_path, rule, "0440", owner, group, validate),
            command,
        ]
    )


def aur_script(
    user: str,
    packages: list[str],
    rule_path: str,
    *,
    paru: str = "paru",
    owner: str = "root",
    group: str = "root",
    validate: str | None = VISUDO,
) -> str:
    cmd = shlex.join(["sudo", "-u", user, "-H", paru, "-S", "--needed", "--noconfirm", *packages])
    return _with_temp_pacman_rule(user, rule_path, owner, group, validate, cmd)


def pkgbuild_script(
    user: str,
    build_dir: str,
    rule_path: str,
    *,
    owner: str = "root",
    group: str = "root",
    validate: str | None = VISUDO,
) -> str:
    build = f"cd {shlex.quote(build_dir)} && makepkg -si --noconfirm --needed --cleanbuild"
    cmd = shlex.join(["sudo", "-u", user, "-H", "sh", "-c", build])
    return _with_temp_pacman_rule(user, rule_path, owner, group, validate, cmd)


_MULTILIB = re.compile(r"^#(\[multilib\])\n#(Include = /etc/pacman.d/mirrorlist)", re.M)


def enable_multilib(text: str) -> str:
    return _MULTILIB.sub(r"\1\n\2", text)


_NOPASSWD = re.compile(r"^%wheel ALL=\(ALL:ALL\) NOPASSWD: ALL$", re.M)


def comment_out_nopasswd(text: str) -> str:
    return _NOPASSWD.sub("# %wheel ALL=(ALL:ALL) NOPASSWD: ALL", text)


INSTALLER_SDDM_CONF = [
    "[Theme]",
    "Current=simple_sddm_2",
    "[General]",
    "InputMethod=qtvirtualkeyboard",
]


def is_installer_sddm_conf(text: str) -> bool:
    """True when /etc/sddm.conf holds only what the Arch-Hyprland installer wrote."""
    return [line.strip() for line in text.splitlines() if line.strip()] == INSTALLER_SDDM_CONF


def srcinfo_version(srcinfo: str) -> str:
    """Version as `pacman -Q` prints it: [epoch:]pkgver-pkgrel."""
    fields = dict(re.findall(r"^\t(pkgver|pkgrel|epoch) = (\S+)$", srcinfo, re.M))
    epoch = f"{fields['epoch']}:" if fields.get("epoch", "0") != "0" else ""
    return f"{epoch}{fields['pkgver']}-{fields['pkgrel']}"


_PRESETS = re.compile(r"^PRESETS=.*$", re.M)
_FALLBACK = re.compile(r"^fallback_\w+=.*\n?", re.M)


def without_fallback_preset(text: str) -> str:
    """mkinitcpio preset that builds only the default image (for an ESP with
    no room for a second UKI)."""
    text = _PRESETS.sub("PRESETS=('default')", text)
    return re.sub(r"\n{3,}", "\n\n", _FALLBACK.sub("", text)).rstrip("\n") + "\n"


def efi_bootnums(efibootmgr_output: str, label: str) -> list[str]:
    """Boot numbers of the entries called exactly ``label``."""
    return re.findall(rf"^Boot([0-9A-F]{{4}})[* ] {re.escape(label)}\t", efibootmgr_output, re.M)


_UNSIGNED_UKI = re.compile(r"^\S+ (/efi/EFI/Linux/\S+\.efi) is not signed", re.M)


def unsigned_ukis(verify_output: str) -> list[str]:
    return _UNSIGNED_UKI.findall(verify_output)


def aur_to_install(packages: list[str], installed: set[str], outdated: str) -> list[str]:
    """Listed packages that are missing or that `paru -Qua` reports as
    outdated, in list order: what `paru -S --needed <all>` would install."""
    stale = {line.split()[0] for line in outdated.splitlines() if line.strip()}
    return [p for p in packages if p not in installed or p in stale]


def nft_ruleset(ports: list[int]) -> str:
    """The local-guard nftables ruleset (as in the Ansible paperless_ai role)."""
    port_list = ", ".join(str(p) for p in ports)
    return (
        "#!/usr/bin/nft -f\n"
        "# Managed by pyinfra (paperless_ai).\n"
        "# Separate table so it never touches Docker's or Tailscale's rules.\n"
        "# The leading create/delete pair makes reloading idempotent.\n"
        "table inet local_guard\n"
        "delete table inet local_guard\n"
        "table inet local_guard {\n"
        "  chain input {\n"
        "    type filter hook input priority filter; policy accept;\n"
        f'    tcp dport {{ {port_list} }} iifname != {{ "lo", "tailscale0" }} drop\n'
        "  }\n"
        "}\n"
    )


def _serve_status(status_json: str) -> dict:
    return json.loads(status_json) if status_json.strip() else {}


def tailscale_funnel_on(status_json: str, port: int) -> bool:
    """True when `tailscale serve status --json` shows Funnel (public internet
    access) on ``port`` for any host name."""
    funnel = _serve_status(status_json).get("AllowFunnel") or {}
    return any(k.endswith(f":{port}") and v for k, v in funnel.items())


def assert_multilib(repo_list: str) -> None:
    if "multilib" not in repo_list.split():
        raise OperationError("multilib repository is not enabled in /etc/pacman.conf")


# ---------------------------------------------------------- fact helpers


def _run(command: str, **kwargs) -> str:
    """Output of ``command`` at execution time ("" when it prints nothing)."""
    return host.get_fact(Command, command=command, **kwargs) or ""


def _read(path: str) -> str | None:
    """Exact contents of ``path``, or None when it does not exist."""
    q = shlex.quote(path)
    out = _run(f"if [ -e {q} ]; then printf Y; base64 -w0 {q}; else printf N; fi")
    return base64.b64decode(out[1:]).decode() if out.startswith("Y") else None


def _stat(path: str) -> tuple[str, str, str] | None:
    """(octal mode, owner, group) of ``path``, or None."""
    q = shlex.quote(path)
    out = _run(f"stat -c '%a %U %G' {q} 2>/dev/null || true").split()
    return (out[0], out[1], out[2]) if len(out) == 3 else None


# ------------------------------------------------------------ operations


@operation()
def multilib_enabled():
    """Fail unless pacman has the multilib repo. Never a change (a
    python.call would always count as one)."""
    assert_multilib(_run("pacman-conf --repo-list"))
    host.noop("multilib is enabled")
    yield from ()


@operation()
def command_available(command: str, hint: str):
    """Fail with ``hint`` unless ``command`` is on PATH. Never a change."""
    if not _run(f"command -v {shlex.quote(command)} || true"):
        raise OperationError(f"{command} is not installed ({hint})")
    host.noop(f"{command} is available")
    yield from ()


@operation()
def validated_file(
    path: str,
    content: str,
    mode: str,
    validate: str | None = None,
    owner: str = "root",
    group: str = "root",
):
    """Write ``path`` with ``content``/mode/owner, checking it with ``validate``
    first. No change when content, mode and owner already match."""
    want = hashlib.sha256(content.encode()).hexdigest()
    have = _run(f"sha256sum {shlex.quote(path)} 2>/dev/null | cut -d' ' -f1")
    if have == want and _stat(path) == (mode.lstrip("0") or "0", owner, group):
        host.noop(f"{path} is up to date")
        return
    yield validated_write_script(path, content, mode, owner, group, validate)


@operation()
def edit_file(path: str, transform: Callable[[str], str], validate: str | None = None):
    """Rewrite ``path`` as ``transform(old)``, keeping its mode and owner."""
    old = _read(path)
    if old is None:
        raise OperationError(f"{path} does not exist")
    new = transform(old)
    if new == old:
        host.noop(f"{path} is up to date")
        return
    mode, owner, group = _stat(path)
    yield validated_write_script(path, new, mode, owner, group, validate)


@operation()
def absent_if(path: str, predicate: Callable[[str], bool]):
    """Remove ``path`` only when it exists and ``predicate(contents)``."""
    text = _read(path)
    if text is None or not predicate(text):
        host.noop(f"{path} kept")
        return
    yield f"rm -f {shlex.quote(path)}"


# Sync, then list pending upgrades. A failed sync fails (no silent skip);
# `pacman -Qu` exits 1 when nothing is pending, which is fine.
UPGRADE_CHECK = "pacman -Sy --noconfirm >/dev/null && { pacman -Qu || true; }"


def upgrade_commands(pending: str | None) -> list[str]:
    """Commands for the system upgrade. ``pending`` is the output of
    UPGRADE_CHECK, or None when not executing (--dry, or the change check of
    a run without -y): then the databases are not synced, since a sync
    without an upgrade is the partial-upgrade state."""
    if pending is None:
        return ["pacman -Syu --noconfirm"]
    return ["pacman -Su --noconfirm"] if pending.strip() else []


@operation()
def system_upgrade():
    """pacman -Syu that reports a change only when packages were upgraded.
    The sync happens in the same operation as the upgrade (no partial upgrade)."""
    pending = _run(UPGRADE_CHECK) if host.state.is_executing else None
    commands = upgrade_commands(pending)
    if not commands:
        host.noop("system is up to date")
        return
    yield from commands


def _locale_key(name: str) -> str:
    return name.lower().replace("-", "")


@operation()
def locale_generated(locale: str):
    if _locale_key(locale) in {_locale_key(n) for n in host.get_fact(Locales)}:
        host.noop(f"{locale} is generated")
        return
    yield "locale-gen"


@operation()
def aur_packages(user: str, packages: list[str], rule_path: str = AUR_RULE):
    """Install missing or outdated AUR packages with paru, as ``user``, with a temporary
    NOPASSWD pacman rule that is removed again on any exit."""
    outdated = _run("paru -Qua 2>/dev/null || true", _sudo=False)
    todo = aur_to_install(packages, set(host.get_fact(PacmanPackages)), outdated)
    if not todo:
        host.noop("all AUR packages are installed and up to date")
        return
    yield aur_script(user, todo, rule_path)


@operation()
def pkgbuild_package(user: str, package: str, build_dir: str, rule_path: str = AUR_RULE):
    """Build and install ``package`` from ``build_dir`` when the installed version
    differs from the PKGBUILD's."""
    srcinfo = _run(f"cd {shlex.quote(build_dir)} && makepkg --printsrcinfo", _sudo=False)
    want = srcinfo_version(srcinfo)
    have = host.get_fact(PacmanPackages).get(package, set())
    if want in have:
        host.noop(f"{package} {want} is installed")
        return
    yield pkgbuild_script(user, build_dir, rule_path)


@operation()
def git_pinned(src: str, dest: str, commit: str):
    """Check out ``src`` at exactly ``commit`` in ``dest``."""
    git = f"git -c safe.directory='*' -C {shlex.quote(dest)}"
    if _run(f"{git} rev-parse HEAD 2>/dev/null || true").strip() == commit:
        host.noop(f"{dest} is at {commit[:12]}")
        return
    if _read(f"{dest}/.git/HEAD") is None:
        yield f"git clone {shlex.quote(src)} {shlex.quote(dest)}"
    yield f"{git} fetch origin && {git} checkout --detach {shlex.quote(commit)}"


@operation()
def secureboot_enroll_and_sign():
    """Enroll custom Secure Boot keys (only while the firmware is in Setup
    Mode) and sign every unsigned UKI, as the Ansible secureboot role does.
    Tested by ci/iso-install.sh (UEFI VM, OVMF in Setup Mode)."""
    status = json.loads(_run("sbctl status --json"))
    if status.get("setup_mode"):
        if _run("test -e /var/lib/sbctl/keys/db/db.key && echo y || true") == "":
            yield "sbctl create-keys"
        # EFI vars for KEK and db are immutable by default; must remove the
        # immutable flag before enrolling.
        yield (
            "find /sys/firmware/efi/efivars -maxdepth 1 \\( -name 'KEK-*' -o -name 'db-*' \\)"
            " -exec chattr -i {} + || true"
        )
        # --microsoft enrolls the Microsoft 3rd-party UEFI CA alongside your
        # own keys, so hardware firmware (NIC, GPU option ROMs) keeps working.
        yield "sbctl enroll-keys --microsoft"
    unsigned = unsigned_ukis(_run("sbctl verify 2>&1 || true"))
    for uki in unsigned:
        yield f"sbctl sign --save {shlex.quote(uki)}"
    if not status.get("setup_mode") and not unsigned:
        host.noop("keys enrolled and all UKIs signed")


@operation()
def secureboot_verified():
    """Fail unless sbctl verify succeeds; remind to enable Secure Boot."""
    out = _run("sbctl verify")
    status = json.loads(_run("sbctl status --json"))
    note = (
        ""
        if status.get("secure_boot")
        else (
            " NEXT STEP: reboot into the UEFI firmware setup and ENABLE Secure Boot;"
            " check afterwards with sbctl status."
        )
    )
    host.noop(f"all EFI images signed:\n{out}{note}")
    yield from ()


@operation()
def tailscale_serve_off(port: int):
    """Remove any `tailscale serve` config on ``port``. Fails when Funnel is
    on for the port: that was public, so a person should look at it."""
    status = _run("tailscale serve status --json 2>/dev/null || true")
    if tailscale_funnel_on(status, port):
        raise OperationError(
            f"tailscale funnel is on for :{port}, which makes it public; "
            f"turn it off with: tailscale funnel {port} off"
        )
    commands = tailscale_serve_off_commands(status, port)
    if not commands:
        host.noop(f"no tailscale serve on :{port}")
        return
    yield from commands


@operation()
def owned_by_root_recursive(path: str):
    """chown -R root:root when any file under ``path`` is not root-owned
    (like Ansible's ``recurse: true``; files.directory checks only the top)."""
    q = shlex.quote(path)
    if not _run(f"find {q} \\( ! -user root -o ! -group root \\) -print -quit 2>/dev/null"):
        host.noop(f"{path} is root-owned")
        return
    yield f"chown -R root:root {q}"


@operation()
def gsetting(schema: str, key: str, value: str):
    q = shlex.quote
    if _run(f"gsettings get {q(schema)} {q(key)}").strip() == value:
        host.noop(f"{schema} {key} is {value}")
        return
    yield f"gsettings set {q(schema)} {q(key)} {q(value)}"


@operation()
def command_unless_exists(path: str, command: str):
    if _run(f"test -e {shlex.quote(path)} && echo y || true"):
        host.noop(f"{path} exists")
        return
    yield command


@operation()
def ukis_rebuilt_if_stale(inputs: list[str], uki_dir: str = "/efi/EFI/Linux"):
    """``mkinitcpio -P`` when one of ``inputs`` is newer than a UKI in
    ``uki_dir`` (or there is none). Decided from mtimes at execution time, so a
    rebuild that failed is tried again on the next run. sbctl's mkinitcpio post
    hook signs the new UKIs."""
    paths = " ".join(shlex.quote(p) for p in inputs)
    stale = _run(
        f"for u in {shlex.quote(uki_dir)}/*.efi; do"
        f' if [ ! -e "$u" ]; then echo none; break; fi;'
        f' find {paths} -newer "$u" -print -quit;'
        " done 2>/dev/null || true",
        _sudo=True,
    )
    if not stale:
        host.noop("UKIs are newer than their inputs")
        return
    yield "mkinitcpio -P"


@operation()
def efi_boot_entries_absent(label: str):
    """Delete every UEFI boot entry called exactly ``label``."""
    nums = efi_bootnums(_run("efibootmgr"), label)
    if not nums:
        host.noop(f"no boot entry {label!r}")
        return
    for num in nums:
        yield f"efibootmgr --quiet --delete-bootnum --bootnum {num}"
