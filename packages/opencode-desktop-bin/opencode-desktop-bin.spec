# Electron payload: stripping corrupts the embedded snapshot
%global debug_package %{nil}
%global __strip /bin/true

# Bundled Electron must not leak into rpm provides/requires
%global __provides_exclude_from ^%{_libdir}/opencode-desktop/.*$
%global __requires_exclude_from ^%{_libdir}/opencode-desktop/.*$

ExclusiveArch:  x86_64

Name:           opencode-desktop-bin
Version:        2.6.7
Release:        0
Summary:        Desktop app for OpenCode, the open source AI coding agent (Electron)
License:        MIT
URL:            https://opencode.ai
Source0:        https://github.com/anomalyco/opencode/releases/download/v%{version}/opencode-desktop-linux-x86_64.rpm
Source1:        https://raw.githubusercontent.com/anomalyco/opencode/v%{version}/LICENSE

# rpm2archive streams the payload as a tarball (libarchive/bsdtar cannot
# parse the RPMv4 containers electron-builder ships in new releases)
BuildRequires:  rpm
BuildRequires:  desktop-file-utils

# Host libs the bundled Electron dlopen()s; the bundle's requires are excluded
Requires:       gtk3
Requires:       nss
Requires:       libsecret
Requires:       alsa-lib
Requires:       libXScrnSaver
# 2.6.1's bundled launcher is a symlink into the CLI package
Requires:       opencode

# renamed from opencode-desktop (pure upstream prebuilt repackage): the plain name
# is gone from OBS; obsoletes auto-migrate installed systems
Provides:       opencode-desktop = %{version}
Obsoletes:      opencode-desktop <= %{version}

%description
Official desktop application (beta) for OpenCode, the open source AI coding
agent. Bundles its own Electron runtime.

%prep
%setup -T -q -c
rpm2archive %{SOURCE0} > payload.tgz
tar -xzf payload.tgz

%build

%install
appdir=%{buildroot}%{_libdir}/opencode-desktop
install -d "$appdir"
cp -a opt/OpenCode/. "$appdir"/
rm -f "$appdir"/resources/app-update.yml

# Upstream's desktop Exec points at the CLI since 2.6.1, so derive the
# launcher from the bundle itself: one top-level executable, whatever its
# name (a regular file or a symlink into the CLI). Fail loud if that changes.
appbins="$(find opt/OpenCode -maxdepth 1 -mindepth 1 \( -type f -o -type l \) -perm /111 -printf '%f\n')"
if [ "$(printf '%s\n' "$appbins" | sed '/^$/d' | wc -l)" -ne 1 ]; then
  echo "cannot resolve the bundled executable (found: ${appbins:-none})" >&2
  exit 1
fi
appbin="$appbins"

# 2.6.7's payload is just a top-level symlink into the CLI
# (ai.opencode -> ../../usr/bin/opencode, anchored at /opt/OpenCode).
# Relocating to %{_libdir} breaks that relative target (it resolves to
# ../usr/usr/bin/opencode) and OBS brp-25-symlink rejects the dangling link
# in the buildroot. Drop the link and exec the CLI directly from the wrapper;
# Requires: opencode covers runtime, while BuildRequires: opencode is
# unresolvable on slowroll (nothing provides opentui = 0.8.4).
if [ -L "opt/OpenCode/$appbin" ]; then
  exec_target=%{_bindir}/opencode
  rm -f "$appdir/$appbin"
else
  exec_target=%{_libdir}/opencode-desktop/$appbin
fi

install -d %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/opencode-desktop <<EOF
#!/bin/sh
exec $exec_target "\$@"
EOF
chmod 755 %{buildroot}%{_bindir}/opencode-desktop

# rpm rejects an empty -f list, and 2.6.x ships neither metainfo nor the
# extra license notices; seed it with the wrapper we always install
filelist=%{_builddir}/%{name}-files.txt
: > "$filelist"
echo "%{_bindir}/opencode-desktop" >> "$filelist"

# Point upstream's desktop entries at our wrapper; keep their file names
# (they follow the app id and changed in the past, 2.6.7 ships two)
for desktop in usr/share/applications/*.desktop; do
  sed -i 's|^Exec=.*|Exec=opencode-desktop %U|' "$desktop"
  install -Dpm644 "$desktop" "%{buildroot}%{_datadir}/applications/${desktop##*/}"
done

for png in usr/share/icons/hicolor/*/apps/*.png; do
  install -Dpm644 "$png" "%{buildroot}%{_datadir}/icons/hicolor/${png#*hicolor/}"
done

# Upstream churns optional payload metadata: ship what is present so a
# rename/removal/reintroduction needs no spec change
for meta in usr/share/metainfo/*.metainfo.xml; do
  [ -f "$meta" ] || continue
  install -Dpm644 "$meta" "%{buildroot}%{_datadir}/metainfo/${meta##*/}"
  echo "%{_datadir}/metainfo/${meta##*/}" >> "$filelist"
done
for lic in LICENSE.electron.txt LICENSES.chromium.html; do
  [ -f "opt/OpenCode/$lic" ] || continue
  install -Dpm644 "opt/OpenCode/$lic" "%{buildroot}%{_datadir}/licenses/%{name}/$lic"
  echo "%{_datadir}/licenses/%{name}/$lic" >> "$filelist"
done

install -pm644 %{SOURCE1} LICENSE

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/*.desktop

%files -f %{_builddir}/%{name}-files.txt
%license LICENSE
%{_libdir}/opencode-desktop/
%{_datadir}/applications/*.desktop
%dir %{_datadir}/icons/hicolor
%dir %{_datadir}/icons/hicolor/*
%dir %{_datadir}/icons/hicolor/*/apps
%{_datadir}/icons/hicolor/*/apps/*.png

%changelog
