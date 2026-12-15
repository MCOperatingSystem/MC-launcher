/*
 * ATLauncher - https://github.com/ATLauncher/ATLauncher
 * Copyright (C) 2013-2022 ATLauncher
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program. If not, see <http://www.gnu.org/licenses/>.
 */
package com.atlauncher.data.mcos;

import java.util.ArrayList;
import java.util.List;

/**
 * MC OS: a mod from the MCOperatingSystem GitHub organisation. One repository is one mod; its newest release holds
 * a jar for each Minecraft version and loader it supports.
 */
public class McosMod {
    /** owner/name of the repository, which is also the id of the mod */
    public String repo;
    public String name;
    public String description;
    public String url;
    /** the "cover image" file in the repository, or null */
    public String coverUrl;
    /** tag of the newest release */
    public String version;
    /**
     * where the mod is meant to run, from builds.json: "client" (players' games only), "server" (servers only),
     * "both", or null when the release doesn't say
     */
    public String side;
    public List<Build> builds = new ArrayList<>();

    /**
     * @param server true for a server, false for a game instance
     * @return whether the mod belongs there. Servers only get mods marked "server" or "both", so client-only mods
     *         like keybind profiles never land on a server; games get everything but server-only mods.
     */
    public boolean isFor(boolean server) {
        if (server) {
            return "server".equals(side) || "both".equals(side);
        }
        return !"server".equals(side);
    }

    public static class Build {
        public String minecraft;
        public String loader;
        public List<File> files = new ArrayList<>();
        /** Modrinth project ids this build needs (like Fabric API) */
        public List<String> modrinthRequires = new ArrayList<>();
    }

    public static class File {
        public String name;
        public String url;
        public String sha512;
        public Long size;
    }

    /**
     * @param loaders the loaders the instance runs, best first
     * @return the build for this Minecraft version and loader, or null if the mod doesn't support them
     */
    public Build findBuild(String minecraftVersion, List<String> loaders) {
        for (String loader : loaders) {
            for (Build build : builds) {
                if (build.minecraft.equals(minecraftVersion) && build.loader.equals(loader)) {
                    return build;
                }
            }
        }
        return null;
    }
}
