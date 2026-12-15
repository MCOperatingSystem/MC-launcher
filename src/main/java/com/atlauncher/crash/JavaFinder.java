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
package com.atlauncher.crash;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;

import com.atlauncher.Data;
import com.atlauncher.FileSystem;
import com.atlauncher.Network;
import com.atlauncher.data.minecraft.JavaRuntime;
import com.atlauncher.data.minecraft.JavaRuntimeManifest;
import com.atlauncher.data.minecraft.JavaRuntimeManifestFileType;
import com.atlauncher.data.minecraft.JavaRuntimes;
import com.atlauncher.gui.dialogs.ProgressDialog;
import com.atlauncher.managers.LogManager;
import com.atlauncher.network.DownloadPool;
import com.atlauncher.prism.PrismInstall;
import com.atlauncher.utils.FileUtils;
import com.atlauncher.utils.OS;

/**
 * MC OS crash helper: finds a Java of a given version on the computer (Prism's downloads, the launcher's Minecraft
 * runtimes, the system's), or downloads Mojang's.
 */
final class JavaFinder {
    private static final Pattern RELEASE_VERSION = Pattern.compile("JAVA_VERSION=\"(?:1\\.)?(\\d+)");
    private static final Pattern RUNTIME_VERSION = Pattern.compile("^(?:1\\.)?(\\d+)");

    private JavaFinder() {
    }

    /**
     * @return the java program of the installed Java closest to this version (the same, or the lowest newer one), or
     *         null
     */
    static Path find(int major) {
        Path best = null;
        int bestMajor = Integer.MAX_VALUE;
        for (Path java : installed()) {
            int version = majorOf(java);
            if (version >= major && version < bestMajor) {
                best = java;
                bestMajor = version;
            }
        }
        return best;
    }

    static List<Path> installed() {
        List<Path> roots = new ArrayList<>();
        PrismInstall prism = PrismInstall.find();
        if (prism != null) {
            roots.add(prism.dataDir.resolve("java"));
        }
        roots.add(FileSystem.MINECRAFT_RUNTIMES);
        roots.add(Paths.get("/usr/lib/jvm"));
        roots.add(Paths.get("/usr/lib64/jvm"));
        roots.add(Paths.get("/opt"));

        List<Path> javas = new ArrayList<>();
        for (Path root : roots) {
            if (!Files.isDirectory(root)) {
                continue;
            }
            try (Stream<Path> files = Files.walk(root, 5)) {
                files.filter(p -> p.getFileName() != null && p.getFileName().toString().equals("release"))
                        .map(release -> release.resolveSibling("bin").resolve(OS.isWindows() ? "java.exe" : "java"))
                        .filter(Files::isExecutable).forEach(javas::add);
            } catch (IOException | RuntimeException e) {
                // a folder we can't read
            }
        }
        return javas;
    }

    /** @return the major version of the Java whose program this is (from its "release" file), or 0 */
    static int majorOf(Path java) {
        try {
            String release = new String(Files.readAllBytes(java.getParent().getParent().resolve("release")),
                    StandardCharsets.UTF_8);
            Matcher m = RELEASE_VERSION.matcher(release);
            return m.find() ? Integer.parseInt(m.group(1)) : 0;
        } catch (IOException | RuntimeException e) {
            return 0;
        }
    }

    /**
     * Downloads Mojang's Java runtime closest to the version into the launcher's Minecraft runtimes.
     *
     * @return its java program, or null
     */
    static Path download(int major, ProgressDialog<Void> progress) {
        if (Data.JAVA_RUNTIMES == null || Data.JAVA_RUNTIMES.getForSystem() == null) {
            return null;
        }
        String component = null;
        JavaRuntime runtime = null;
        int bestMajor = Integer.MAX_VALUE;
        for (Map.Entry<String, List<JavaRuntime>> entry : Data.JAVA_RUNTIMES.getForSystem().entrySet()) {
            if (entry.getValue() == null || entry.getValue().isEmpty() || entry.getKey().contains("snapshot")) {
                continue;
            }
            JavaRuntime candidate = entry.getValue().get(0);
            Matcher m = RUNTIME_VERSION.matcher(candidate.version.name);
            int version = m.find() ? Integer.parseInt(m.group(1)) : 0;
            if (version >= major && version < bestMajor) {
                component = entry.getKey();
                runtime = candidate;
                bestMajor = version;
            }
        }
        if (runtime == null) {
            return null;
        }
        try {
            JavaRuntimeManifest manifest = com.atlauncher.network.Download.build().setUrl(runtime.manifest.url)
                    .size(runtime.manifest.size).hash(runtime.manifest.sha1)
                    .downloadTo(FileSystem.MINECRAFT_RUNTIMES.resolve(component).resolve("manifest.json"))
                    .asClassWithThrow(JavaRuntimeManifest.class);
            Path systemDir = FileSystem.MINECRAFT_RUNTIMES.resolve(component).resolve(JavaRuntimes.getSystem());
            Path home = systemDir.resolve(component);
            FileUtils.createDirectory(home);
            manifest.files.forEach((name, file) -> {
                if (file.type == JavaRuntimeManifestFileType.DIRECTORY) {
                    FileUtils.createDirectory(home.resolve(name));
                }
            });
            DownloadPool pool = new DownloadPool();
            manifest.files.forEach((name, file) -> {
                if (file.type == JavaRuntimeManifestFileType.FILE) {
                    pool.add(new com.atlauncher.network.Download().setUrl(file.downloads.raw.url)
                            .downloadTo(home.resolve(name)).hash(file.downloads.raw.sha1)
                            .size(file.downloads.raw.size).executable(file.executable)
                            .withHttpClient(Network.createProgressClient(progress)));
                }
            });
            DownloadPool small = pool.downsize();
            progress.setTotalBytes(small.totalSize());
            small.downloadAll();
            if (small.any()) {
                throw new IOException("Java runtime download could not be verified");
            }
            Files.write(systemDir.resolve(".version"), runtime.version.name.getBytes(StandardCharsets.UTF_8));
            Path java = home.resolve("bin").resolve(OS.isWindows() ? "java.exe" : "java");
            return Files.isExecutable(java) ? java : null;
        } catch (IOException e) {
            LogManager.logStackTrace("Crash helper couldn't download Java " + major, e);
            return null;
        }
    }
}
