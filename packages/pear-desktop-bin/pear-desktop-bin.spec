# Electron payload: stripping corrupts the embedded snapshot, and the
# debugsource list would be empty anyway
%global debug_package %{nil}
%global __strip /bin/true

# Bundled Electron must not leak into rpm provides/requires
%global __provides_exclude_from ^%{_libdir}/pear-desktop/.*$
%global __requires_exclude_from ^%{_libdir}/pear-desktop/.*$

# single definition of the upstream desktop-file id
%global desktop_id com.github.th-ch.youtube-music

ExclusiveArch:  x86_64

Name:           pear-desktop-bin
Version:        3.12.1
Release:        0
Summary:        YouTube Music Desktop App including custom plugins (Electron)

License:        MIT AND BSD-2-Clause AND BSD-3-Clause AND LGPL-2.1-or-later AND Apache-2.0 AND Zlib
URL:            https://github.com/pear-devs/pear-desktop
Source0:        https://github.com/pear-devs/pear-desktop/releases/download/v%{version}/youtube-music-%{version}.x86_64.rpm
Source1:        https://raw.githubusercontent.com/pear-devs/pear-desktop/v%{version}/license

# rpm2archive streams the payload as a tarball (libarchive/bsdtar cannot
# parse the RPMv4 containers electron-builder ships since 3.12.1)
BuildRequires:  rpm
BuildRequires:  desktop-file-utils

Requires:       gtk3
Requires:       nss
Requires:       libsecret
Requires:       alsa-lib
Requires:       libXScrnSaver

# renamed from pear-desktop (pure upstream prebuilt repackage): the plain name
# is gone from OBS; obsoletes auto-migrate installed systems
Provides:       pear-desktop = %{version}
Obsoletes:      pear-desktop <= %{version}

%description
Pear Desktop is a YouTube Music Desktop App including custom plugins,
bringing a native look and feel to the YouTube Music streaming service.
It bundles its own Electron runtime.

%prep
%setup -T -q -c
rpm2archive %{SOURCE0} > payload.tgz
tar -xzf payload.tgz

%build

%install
appdir=%{buildroot}%{_libdir}/pear-desktop
install -d "$appdir"
cp -a "opt/YouTube Music/." "$appdir"/
rm -f "$appdir"/resources/app-update.yml

install -d %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/pear-desktop <<EOF
#!/bin/sh
exec %{_libdir}/pear-desktop/youtube-music "\$@"
EOF
chmod 755 %{buildroot}%{_bindir}/pear-desktop

# rpm rejects an empty -f list; seed it with the wrapper we always install
filelist=%{_builddir}/%{name}-files.txt
: > "$filelist"
echo "%{_bindir}/pear-desktop" >> "$filelist"

# Upstream desktop Exec points into the bundle; rewrite to our wrapper
sed -i 's|^Exec=.*|Exec=pear-desktop %U|' "usr/share/applications/%{desktop_id}.desktop"
grep -q '^Exec=pear-desktop' "usr/share/applications/%{desktop_id}.desktop" || {
    echo "Exec= rewrite failed in %{desktop_id}.desktop" >&2
    exit 1
}
echo 'Keywords=pear;pear-desktop;music;player;' >> "usr/share/applications/%{desktop_id}.desktop"
install -Dpm644 "usr/share/applications/%{desktop_id}.desktop" \
  %{buildroot}%{_datadir}/applications/%{desktop_id}.desktop

for png in usr/share/icons/hicolor/*/apps/*.png; do
  install -Dpm644 "$png" "%{buildroot}%{_datadir}/icons/hicolor/${png#*hicolor/}"
done

install -pm644 %{SOURCE1} LICENSE
# Electron-builder optional notice files: ship them only when present
for lic in LICENSE.electron.txt LICENSES.chromium.html; do
  [ -f "opt/YouTube Music/$lic" ] || continue
  install -Dpm644 "opt/YouTube Music/$lic" "%{buildroot}%{_datadir}/licenses/%{name}/$lic"
  echo "%{_datadir}/licenses/%{name}/$lic" >> "$filelist"
done

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/*.desktop

%files -f %{_builddir}/%{name}-files.txt
%license LICENSE
%{_libdir}/pear-desktop/
%{_datadir}/applications/*.desktop
# OBS check-filelist FAILs on unowned hicolor dirs
%dir %{_datadir}/icons/hicolor
%dir %{_datadir}/icons/hicolor/*
%dir %{_datadir}/icons/hicolor/*/apps
%{_datadir}/icons/hicolor/*/apps/*.png

%changelog
