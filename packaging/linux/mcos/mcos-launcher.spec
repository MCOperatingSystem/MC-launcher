# Built by packaging/linux/mcos/build-packages.sh:
# rpmbuild -bb --define "mcosversion X" --define "stage DIR" (DIR: the files, already laid out by that script)
Name:           mcos-launcher
Version:        %{mcosversion}
Release:        1
Summary:        MC OS Minecraft launcher, with Prism Launcher to start the game
License:        GPL-3.0-or-later
URL:            https://github.com/MCOperatingSystem/MC-launcher
ExclusiveArch:  x86_64
Requires:       java >= 1:17
Requires:       xrandr

# Prism Launcher comes as its official build, which carries its own libraries
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
AutoReqProv:    no

%description
A Minecraft launcher for MC OS, forked from ATLauncher. It installs Minecraft, Fabric, Quilt,
Forge and NeoForge, and modpacks from Modrinth. It connects only to Modrinth, Microsoft (sign-in),
Mojang (the game) and the mod loaders' own servers. The game starts through an unmodified Prism
Launcher, which comes with this package and stays out of the menus.

%install
cp -a %{stage}/. %{buildroot}/

%files
/usr/bin/mcos-launcher
/usr/share/mcos-launcher
/usr/lib/mcos-launcher
/usr/share/applications/mcos-launcher.desktop
/usr/share/pixmaps/mcos-launcher.png
