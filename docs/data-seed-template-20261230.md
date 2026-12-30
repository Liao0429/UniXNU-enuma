# macOS Data seed — formal template version (enuma, 2026-12-30)

## What upstream does

- UniXNU main `scripts/make-macos-data-seed.py` (macOS host only: `hdiutil`/`ditto`, root):
  a new Data volume holds the OS volume's `/System/Library/Templates/Data`. The packed
  seed travels in every payload (DBRDISK1, ≤256 MiB), so the ~0.8 GiB template is not
  copied whole:
  - KEEP real files: `private/`, `Users/`, `Library/Preferences/`, `Library/Keychains/`
  - READONLY dirs become one symlink each into the template (signed bundles):
    `Library/Apple`, `Library/Application Support/Apple`, `Library/Documentation`,
    `Library/WebServer`
  - every other regular file becomes a symlink to `/System/Library/Templates/Data/<rel>`
  - `--skip-setup`: `/private/var/db/.AppleSetupDone` + managed `SkipSetupItems` plist
    (28 items); optional `--user`/`--auto-login` local admin (not used here)
  - `--volume-uuid` pins the Data UUID the kernel mounts
    (`CONFIG_XNU_OWNER_DATA_VOLUME_UUID`), so a seed can be replaced without a kernel build
- pipa `scripts/make-macos-data-seed-linux.py`: Linux-native APFS writer (mkapfs +
  hand-built catalog/OMAP/extentref/spaceman, apfsck-verified, DBRDISK1 pack).
  Skeleton mode = 66 hardcoded firmlink dirs + 4 READONLY symlinks + skip-setup files.
  Its `--template-from` mode parses the OS image with an external `apfs.py` + liblzfse
  LZVN decoder (neither was present on the NAS).
- pipa/enuma `board.toml` `[os_overrides."macos-27.3-26C5035r".payload.runtime]`:
  `data_seed_tool = "scripts/make-macos-data-seed.py"`, `skip_setup = false`,
  `data_gib = 60` (pipa) / `180` (enuma). `runtime.py` calls the seed tool as
  `tool OS OUTPUT --gib N [--skip-setup]` and, with `skip_setup = true`, would also
  request a lab auto-login user — so both values stay as they are; the Linux seed
  already carries the skip-setup files.
- enuma `configs/enuma_macos_defconfig`:
  `CONFIG_XNU_OWNER_DATA_VOLUME_UUID="E730F698-2695-498F-955A-1AE2B6AEE7ED"`.
  The formal seed reuses this UUID (and the skeleton's container UUID), so no kernel
  rebuild is needed to swap seeds. The defconfig comment calling it a pipa placeholder
  is now stale; update it at the next kernel rebuild (a comment-only edit would still
  churn the config hash).

## What was added here

`scripts/make-macos-data-seed-linux.py` = pipa Linux builder + enuma adaptations:

- `--template-dir DIR`: populate from a read-only mounted
  `System/Library/Templates/Data` (apfs-fuse) with the upstream KEEP/READONLY/link
  rules above, preserving template uid/gid/mode and symlink targets, then ensuring the
  66 fallback dirs (7 were not in the template) and the skip-setup files.
  apfs-fuse presents decmpfs files decompressed, so KEEP files are stored as plain
  data forks; `com.apple.decmpfs`/`com.apple.ResourceFork` store xattrs are dropped
  (194 of the 230 compressed KEEP files are decmpfs type 8, whose ResourceFork is the
  compression store; 36 are type 9 inline), as is `com.apple.rootless` (1 KEEP file;
  macOS `ditto` drops the restricted flag under SIP likewise). No ACLs/bsd-flags/
  hardlinks exist in this template (verified: 0 hardlinked files, 0 non-ASCII
  paths/targets, 0 special files); the builder now errors instead of silently
  dropping unsupported entry types.
- `--manifest-out FILE`: populated-tree TSV (kind/mode/uid/gid/size/path/target,
  no contents) — `docs/data-seed-template-manifest.tsv`, 9,731 entries.
- `--timestamp-ns`: fixed inode timestamps; also pins APSB `apfs_last_mod_time`
  (0x100) and `apfs_formatted_by.timestamp` (0x130, the one field mkapfs stamps with
  the wall clock) so rebuilds are byte-identical.
- Personal-path defaults removed: `--apfsprogs-dir` defaults to `$APFSPROGS_DIR` or
  `~/unixnu-enuma-macos/toolchain-user/apfsprogs-src`, `--unixnu-dir` to `$UNIXNU_DIR`
  (required), `--sparse-tmp-dir` to the output directory, `--gib` default 180.

## Reproduce (NAS)

```sh
cd ~/unixnu-enuma-macos
mkdir -p seed-template-20261230/os-mount seed-template-20261230/out
nice -n 10 ionice -c2 -n7 toolchain-user/apfs-fuse-src/build/apfs-fuse -o ro \
  out-stage1/ipsw/26C5035r/141-22233-021.dmg seed-template-20261230/os-mount
nice -n 10 ionice -c2 -n7 toolchain-user/bin/python3 \
  work-enuma/scripts/make-macos-data-seed-linux.py \
  seed-template-20261230/out/data-template.dbr \
  --gib 180 \
  --volume-uuid E730F698-2695-498F-955A-1AE2B6AEE7ED \
  --container-uuid 4E2AA7C0-B0A6-4D3C-A19F-634BEDC6EE04 \
  --timestamp-ns 1798542308076337144 \
  --template-dir seed-template-20261230/os-mount/root/System/Library/Templates/Data \
  --manifest-out seed-template-20261230/out/manifest.tsv \
  --unixnu-dir ~/unixnu-enuma-macos/repos/UniXNU \
  --apfsprogs-dir ~/unixnu-enuma-macos/toolchain-user/apfsprogs-src
fusermount3 -u seed-template-20261230/os-mount
```

`--timestamp-ns` is the OS image mtime (2026-12-29 19:05:08.076337144 +0800).
The seed binary itself is installation state and never goes in the repo.

## Measured result (2026-12-30, NAS, nice/ionice, disk 27 GiB free before/after)

| | skeleton (runtime/data.dbr) | formal template seed |
|---|---|---|
| logical size | 193,273,528,320 B (180 GiB) | same |
| packed size | 139,376 B | 24,572,016 B (23.43 MiB) |
| packed sha256 | `5656a469…b5f24` | `f377765a…d116d` |
| seed identity sha256 | `e060229f…9032c1` | `3fe46671…2f470` |
| volume UUID | `E730F698-…-1AE2B6AEE7ED` | same (= defconfig) |
| container UUID | `4E2AA7C0-…-634BEDC6EE04` | same |
| directories | 66 (+root) | 2,923 (2,916 template + 7 fallback) |
| real files | 2 (skip-setup) | 575 (573 KEEP + 2 skip-setup) |
| symlinks | 4 (READONLY) | 6,233 (6,208 linked files + 21 template + 4 READONLY) |
| KEEP bytes | 0 | 18,923,999 B (largest: gk.db 8,343,552; gkopaque.db 6,062,080) |
| catalog | — | 26,825 records, 862 leaves, depth 2, OMAP 872 entries |
| apfsck | PASS (rc 0, silent) | PASS raw + PASS DBR round-trip + PASS independent unpack |

Template inventory behind the numbers: 2,916 dirs, 573 KEEP files (18.9 MB),
6,208 link-ified files (827,745,375 B of template content behind symlinks),
21 template symlinks, 4 READONLY dirs (9,780 entries / 261,814,118 B behind
4 symlinks). dslocal is populated: 132 users, 161 groups, 8 aliases.
Skip-setup: `.AppleSetupDone` (0 B) + `SkipSetupItems` with 28 items.

Verification beyond the builder's own apfsck×2: rebuilt twice → byte-identical
(`cmp` clean); unpacked, apfsck rc 0, mounted read-only with apfs-fuse and compared
all 9,731 manifest rows (existence/kind/mode/uid/gid/size/target: 0 errors), all
573 KEEP files hash-equal to the template source, all 6,212 linked/READONLY targets
exist in the OS template. Build wall time ~1 s at nice 10 / ionice idle-class.

## Not done / next steps

- Swapped into `runtime/data.dbr` 2026-12-30 and payload/bootimg repacked:
  payload content 174,639,843 B, FAT free 22,738,944 B of the 189 MiB volume
  (scratch-data.img = 24,572,016 B formal seed), payload.img sha256
  `db1d647734485a69398847af05cce938150d9e897516ba707bc0a00803bb10bd`,
  boot.img 200,376,320 B sha256
  `7901e4399e188cfe09c491d64bdb5e35df0fdfed0e7f19048b1af5672673978e`
  (192 MiB slot margin 950,272 B). `runtime/inputs.json` now pins the formal
  seed SHA-256; skeleton seed/payload/boot backed up on NAS as
  `*.bak-skeleton-20261230`. Logs: `logs/20261230/payload-seed-template-20261230.log`,
  `logs/20261230/bootimg-seed-template-20261230.log` (payload first attempt
  failed on the IPSW size query through the LAN proxy; direct connection RC=0).
- No local user / auto-login in the seed (upstream `--user` is Mac-tool-only;
  first boot still goes through loginwindow account creation unless a user is
  added to dslocal + home + `.skipbuddy` in the Linux builder).
- xattrs beyond symlink targets, ACLs and bsd flags are not carried (see above);
  timestamps are the fixed build timestamp, not per-file template times.
- Hardware acceptance pending: nothing was flashed, no partition touched,
  LineageOS data untouched. RAM fastboot boot verification needs owner confirmation.
