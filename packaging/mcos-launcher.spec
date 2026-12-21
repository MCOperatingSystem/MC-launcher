# Built by packaging/build-packages.sh:
# rpmbuild -bb --define "mcosversion X" --define "stage DIR" (DIR: the files, already laid out)
Name:           mcos-launcher
Version:        %{mcosversion}
Release:        1
Summary:        MC OS Minecraft launcher, with Prism Launcher to start the game
License:        GPL-3.0-or-later
URL:            https://github.com/MCOperatingSystem/MC-launcher
ExclusiveArch:  x86_64 aarch64
Requires:       python3 >= 3.10
Requires:       python3-pyqt6
Requires:       qt6-qtimageformats
Requires:       python3-pyqt6-webengine
Requires:       python3-xlib
Requires:       xorg-x11-server-Xvfb
Requires:       java >= 1:17

# Prism Launcher comes as its official build, which carries its own libraries
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
AutoReqProv:    no

%description
The MC OS Minecraft launcher: MC OS packs, Modrinth modpacks or your own pack with the
Minecraft version and mod loader you pick. The game and the Microsoft sign-in go through an
unmodified Prism Launcher, which comes with this package and never shows up on its own.

%install
cp -a %{stage}/. %{buildroot}/

%files
/usr/bin/mcos-launcher
/usr/share/mcos-launcher
/usr/lib/mcos-launcher
/usr/share/applications/mcos-launcher.desktop
/usr/share/pixmaps/mcos-launcher.png
