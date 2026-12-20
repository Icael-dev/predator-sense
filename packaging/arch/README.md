# Arch Linux / AUR Packaging

This directory contains the AUR-ready recipe for **`predatorsense-dkms`**:

| File | Purpose |
| --- | --- |
| `PKGBUILD` | Builds and packages userspace + DKMS sources + `sysusers.d` |
| `predatorsense.install` | Post-install and post-upgrade guidance |
| `predatorsense.sysusers` | Declares the `predatorsense` group via `systemd-sysusers` |

## 1. Local test build (before pushing to GitHub)

To test the package directly from your local checkout:

```bash
VER=$(tr -d '[:space:]' < VERSION)
git archive --format=tar.gz --prefix="predator-sense-${VER}/" \
    -o "packaging/arch/predatorsense-dkms-${VER}.tar.gz" HEAD
cd packaging/arch
makepkg -Cfs --skipchecksums
```

Inspect the built `.pkg.tar.zst` archive before installing:

```bash
tar -tf predatorsense-dkms-*.pkg.tar.zst | head -n 60
```

Remove the temporary tarball/package artifacts when finished so they are not
committed to Git.

## 2. Publish to GitHub & AUR

1. Push the repository and tag `v<VERSION>` to GitHub:
   ```bash
   git push origin main --follow-tags
   ```
2. Update `url=` in `PKGBUILD` if your repository URL differs from
   `https://github.com/Icael-dev/predator-sense`.
3. Update `pkgver` and compute real checksums (`pacman-contrib`):
   ```bash
   cd packaging/arch
   updpkgsums
   ```
4. Generate `.SRCINFO`:
   ```bash
   makepkg --printsrcinfo > .SRCINFO
   ```
5. Verify a clean build:
   ```bash
   makepkg -Cfs
   ```
6. Copy `PKGBUILD`, `.SRCINFO`, `predatorsense.install`, and
   `predatorsense.sysusers` into your AUR git clone and push!
