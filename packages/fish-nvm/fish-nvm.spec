Name:           fish-nvm
Version:        3.1.0
Release:        0
Summary:        The Node.js version manager for fish
License:        MIT
URL:            https://github.com/jorgebucaran/nvm.fish
Source0:        fish-nvm-%{version}.tar.gz
BuildArch:      noarch

Requires:       fish
# version downloads (curl) and tarball extraction (tar) are unguarded
Requires:       curl
Requires:       tar

%description
The Node.js version manager for fish: install, switch and remove Node
versions with a fast, simple interface built around fish abbreviations.

%prep
%setup -q -n nvm.fish-%{version}

%build

%install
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

# upstream drops vendor dirs between releases (autopair 2.1.0 ships only
# conf.d): derive the packaged file list from what %install actually placed
# in the buildroot instead of globbing dirs that may be gone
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
