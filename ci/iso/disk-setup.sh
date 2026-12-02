#!/usr/bin/env bash
# CI ONLY: the manual disk steps listed in the pre-install.sh header, for the
# ISO install test (ci/iso-install.sh). Keep in step with that header. Real
# machines are set up by hand, as the README describes.
#
#   disk-setup.sh <disk> <passphrase-file>
#
# Layout: GPT, 1 GiB ESP (<disk>1), LUKS2 on the rest (<disk>2) opened as
# cryptlvm, LVM VG vg0 with root (30G) and home (the rest), no swap (so the
# no-swap branch of pre-install.sh runs). ext4/vfat, mounted at /mnt,
# /mnt/efi and /mnt/home.
set -euo pipefail
[[ -d /run/archiso ]] || { echo "refusing: not running on the Arch ISO" >&2; exit 1; }
[[ $# -eq 2 && -b "$1" && -f "$2" ]] || { echo "usage: $0 <disk> <passphrase-file>" >&2; exit 2; }
disk="$1" key="$2"
p() { echo "$disk$1"; } # vda1; an nvme disk would need a p, not used in CI

sgdisk --zap-all "$disk"
sgdisk -n1:0:+1G -t1:ef00 -c1:EFI -n2:0:0 -t2:8309 -c2:luks "$disk"
partprobe "$disk"; udevadm settle

cryptsetup luksFormat --batch-mode --type luks2 --key-file "$key" "$(p 2)"
cryptsetup open --key-file "$key" "$(p 2)" cryptlvm

pvcreate /dev/mapper/cryptlvm
vgcreate vg0 /dev/mapper/cryptlvm
lvcreate -L 30G vg0 -n root
lvcreate -l 100%FREE vg0 -n home

mkfs.ext4 -q /dev/vg0/root
mkfs.ext4 -q /dev/vg0/home
mkfs.fat -F32 "$(p 1)"

mount /dev/vg0/root /mnt
mkdir -p /mnt/{efi,home,boot}
mount /dev/vg0/home /mnt/home
mount "$(p 1)" /mnt/efi
lsblk "$disk"
