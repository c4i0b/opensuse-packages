Name:           fish-gitnow
Version:        2.13.0
Release:        0
Summary:        Speed up your Git workflow with these few fish shell keybindings
License:        MIT
URL:            https://github.com/joseluisq/gitnow
Source0:        fish-gitnow-%{version}.tar.gz
BuildArch:      noarch

Requires:       fish
Requires:       git

%description
Speed up your Git workflow with these few fish shell keybindings: stage,
commit, switch branches, stash and more, all from quick two-letter
bindings grouped by task.

%prep
%setup -q -n gitnow-%{version}

%build

%install
install_vendor() {
  # $2: vendor subdir; conf.d already ends in .d, the others do not
  [ -d "$1" ] || return 0
  for f in "$1"/*.fish; do
    install -Dpm644 "$f" "%{buildroot}%{_datadir}/fish/vendor_$2/$(basename "$f")"
  done
}
install -Dpm644 conf.d/gitnow.fish %{buildroot}%{_datadir}/fish/vendor_conf.d/gitnow.fish
install -Dpm644 conf.d/.gitnow %{buildroot}%{_datadir}/fish/vendor_conf.d/.gitnow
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
%doc README.md
%dir %{_datadir}/fish

%changelog
