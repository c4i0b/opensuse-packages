# Electron payload: stripping corrupts the embedded snapshot (and the
# bundled sunshine/remote-desktop runtime ships upstream debug info)
%global debug_package %{nil}
%global __strip /bin/true

# Bundled Electron (plus cua-driver/sunshine helpers and node ELF addons)
# must not leak into rpm provides/requires
%global __provides_exclude_from ^%{_libdir}/openbot/.*$
%global __requires_exclude_from ^%{_libdir}/openbot/.*$

ExclusiveArch:  x86_64

Name:           openbot-bin
Version:        0.96.5
Release:        0
Summary:        Local-first desktop workspace for persistent AI teammates (Electron)
License:        PolyForm-Noncommercial-1.0.0
URL:            https://github.com/nightly-labs/openbot
Source0:        https://github.com/nightly-labs/openbot/releases/download/v%{version}/OpenBot-%{version}-x86_64.AppImage
Source1:        https://raw.githubusercontent.com/nightly-labs/openbot/v%{version}/LICENSE
Source2:        https://raw.githubusercontent.com/nightly-labs/openbot/v%{version}/build/icon.svg

BuildRequires:  desktop-file-utils

# Host libs the bundled Electron dlopen()s; the bundle's requires are excluded
Requires:       gtk3
Requires:       nss
Requires:       libsecret
Requires:       alsa-lib
Requires:       libXScrnSaver
# Directly NEEDED by the bundled Electron main binary
Requires:       libgbm1
# Optional remote-desktop (sunshine) runtime binaries
Recommends:     libnuma1
Recommends:     libva2
Recommends:     libevdev2
Recommends:     libpulse0

# renamed from openbot (pure upstream prebuilt repackage): the plain name
# is gone from OBS; obsoletes auto-migrate installed systems
Provides:       openbot = %{version}
Obsoletes:      openbot <= %{version}

%description
OpenBot is a local-first desktop workspace for persistent AI teammates: every
agent gets its own workspace and conversation, with local FIFO queues, file
transfers, an embedded browser, and agent-to-agent messaging in one desktop
app. It supports the local Codex App Server, Claude Code, Grok, OpenCode,
Gemini, Cursor, Cline, Kimi, Devin, GitHub Copilot, Mistral and Hermes through
ACP. Agents run with full access after the explicit first-launch consent.

This package repackages the upstream AppImage with its bundled Electron
runtime. License is PolyForm Noncommercial 1.0.0: noncommercial use only.

%prep
%setup -T -q -c
# The AppImage runtime is a static-pie ELF; --appimage-extract unpacks the
# squashfs payload without FUSE
cp %{SOURCE0} OpenBot.AppImage
chmod +x OpenBot.AppImage
./OpenBot.AppImage --appimage-extract > /dev/null

%build

%install
appdir=%{buildroot}%{_libdir}/openbot
install -d "$appdir"
cp -a squashfs-root/. "$appdir"/
# AppImage-internal integration files are replaced by distro equivalents;
# app-update.yml would make electron-updater self-update around the RPM
rm -f "$appdir"/AppRun "$appdir"/.DirIcon "$appdir"/openbot.desktop \
      "$appdir"/openbot.png "$appdir"/resources/app-update.yml

install -d %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/openbot <<'EOF'
#!/bin/sh
# Bundled Electron dlopen()s the appindicator/notify set from usr/lib
appdir=%{_libdir}/openbot
export LD_LIBRARY_PATH="$appdir/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$appdir/openbot" "$@"
EOF
chmod 755 %{buildroot}%{_bindir}/openbot

# rpm rejects an empty -f list; seed it with the wrapper we always install
filelist=%{_builddir}/%{name}-files.txt
: > "$filelist"
echo "%{_bindir}/openbot" >> "$filelist"

# Upstream desktop Exec points at the AppImage AppRun; rewrite to our wrapper
install -Dpm644 squashfs-root/openbot.desktop \
  %{buildroot}%{_datadir}/applications/openbot.desktop
sed -i -e 's|^Exec=.*|Exec=openbot %U|' -e '/^X-AppImage-Version=/d' \
  %{buildroot}%{_datadir}/applications/openbot.desktop

install -Dpm644 %{SOURCE2} \
  %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/openbot.svg

install -pm644 %{SOURCE1} LICENSE
# Electron-builder optional notice files: ship them only when present
for lic in LICENSE.electron.txt LICENSES.chromium.html; do
  [ -f "squashfs-root/$lic" ] || continue
  install -Dpm644 "squashfs-root/$lic" "%{buildroot}%{_datadir}/licenses/%{name}/$lic"
  echo "%{_datadir}/licenses/%{name}/$lic" >> "$filelist"
done

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/openbot.desktop

%files -f %{_builddir}/%{name}-files.txt
%license LICENSE
%{_libdir}/openbot/
%{_datadir}/applications/openbot.desktop
%dir %{_datadir}/icons/hicolor
%dir %{_datadir}/icons/hicolor/scalable
%dir %{_datadir}/icons/hicolor/scalable/apps
%{_datadir}/icons/hicolor/scalable/apps/openbot.svg

%changelog
