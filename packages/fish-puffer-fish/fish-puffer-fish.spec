Name:           fish-puffer-fish
Version:        1.1.0
Release:        0
Summary:        Text objects and double-tap key bindings for the fish shell (puffer-fish)
License:        MIT
URL:            https://github.com/nickeb96/puffer-fish
Source0:        fish-puffer-fish-%{version}.tar.gz
BuildArch:      noarch

Requires:       fish

%description
Text objects and double-tap key bindings for the fish shell: expand
commands to pipelines, arguments and options with a few extra taps of
the Tab key.

%prep
%setup -q -n puffer-fish-%{version}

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
%license LICENSE
%dir %{_datadir}/fish

%changelog
