#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p dist
for source in packages/monitor packages/collector packages/docker-logs; do
  name=$(sed -n 's/^Package: //p' "$source/DEBIAN/control")
  version=$(sed -n 's/^Version: //p' "$source/DEBIAN/control")
  root=$(mktemp -d)
  trap 'rm -rf "$root"' EXIT
  cp -a "$source/." "$root/"
  chmod 755 "$root" "$root/DEBIAN"
  for f in preinst postinst prerm postrm; do
    if [[ -f "$root/DEBIAN/$f" ]]; then chmod 755 "$root/DEBIAN/$f"; sh -n "$root/DEBIAN/$f"; fi
  done
  install -m 644 LICENSE "$root/usr/share/doc/$name/copyright"
  find "$root" -name __pycache__ -type d -prune -exec rm -rf {} +
  dpkg-deb --root-owner-group --build "$root" "dist/${name}_${version}_all.deb"
  rm -rf "$root"
  trap - EXIT
done
(cd dist && sha256sum ./*.deb > SHA256SUMS)
