# Template: Fish shell plugin (validated by packages/fisher).
# Invariant: noarch, no build step. Files drop into the fish vendor dirs,
# which must be owned via %dir or OBS check-filelist FAILs. Upstream drops
# vendor dirs between releases (autopair 2.1.0 ships only conf.d), so the
# %files list is generated from the installed tree (linter rule
# guarded-install-filelist). Requires: fish because the plugin is inert
# without it.
# Changelog lives in <name>.changes (OBS merges it into %changelog).
Name:           __NAME__
Version:        __VERSION__
Release:        0
Summary:        __SUMMARY__
License:        __LICENSE__
URL:            __URL__
Source0:        __SOURCE0__
BuildArch:      noarch

Requires:       fish

%description
__DESCRIPTION__

%prep
%setup -q

%build

%install
# Upstream ships different vendor dirs between releases (autopair 2.1.0
# dropped functions/ and completions/): skip missing dirs and derive %files
# from the buildroot instead of hardcoding dirs a bump may remove.
install_vendor() {
  # $2: vendor subdir; conf.d already ends in .d, the others do not
  [ -d "$1" ] || return 0
  for f in "$1"/*.fish; do
    install -Dpm644 "$f" "%{buildroot}%{_datadir}/fish/vendor_$2/$(basename "$f")"
  done
}
install_vendor conf.d conf.d
install_vendor functions functions.d
install_vendor completions completions.d
filelist=%{_builddir}/%{name}-files.txt
fishdir=%{buildroot}%{_datadir}/fish
[ -d "$fishdir" ] || { echo "error: upstream ships no fish files" >&2; exit 1; }
find "$fishdir" -mindepth 1 | sort | while IFS= read -r path; do
  rel="${path#%{buildroot}}"
  if [ -d "$path" ]; then echo "%dir $rel"; else echo "$rel"; fi
done > "$filelist"
[ -s "$filelist" ] || { echo "error: upstream ships no fish files" >&2; exit 1; }

%files -f %{_builddir}/%{name}-files.txt
%license LICENSE.md
%dir %{_datadir}/fish

%changelog
