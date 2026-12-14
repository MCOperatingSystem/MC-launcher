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
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Optional;

import com.atlauncher.App;
import com.atlauncher.data.DisableableMod;
import com.atlauncher.data.Instance;
import com.atlauncher.data.Type;
import com.atlauncher.data.curseforge.CurseForgeFile;
import com.atlauncher.data.curseforge.CurseForgeProject;
import com.atlauncher.data.mcos.McosMod;
import com.atlauncher.data.minecraft.loaders.LoaderVersion;
import com.atlauncher.data.modrinth.ModrinthChannel;
import com.atlauncher.data.modrinth.ModrinthDependency;
import com.atlauncher.data.modrinth.ModrinthDependencyType;
import com.atlauncher.data.modrinth.ModrinthProject;
import com.atlauncher.data.modrinth.ModrinthProjectType;
import com.atlauncher.data.modrinth.ModrinthSearchHit;
import com.atlauncher.data.modrinth.ModrinthSearchResult;
import com.atlauncher.data.modrinth.ModrinthVersion;
import com.atlauncher.gui.dialogs.ProgressDialog;
import com.atlauncher.managers.LogManager;
import com.atlauncher.network.NetworkClient;
import com.atlauncher.utils.CurseForgeApi;
import com.atlauncher.utils.Hashing;
import com.atlauncher.utils.McosModsApi;
import com.atlauncher.utils.ModrinthApi;
import com.atlauncher.utils.OS;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;

/**
 * MC OS crash helper: fixes what {@link CrashDiagnosis} found, on the launcher's instance. Safe fixes (install a
 * missing mod, swap a mod for the build made for this Minecraft version, update the mod loader, pick the right Java,
 * change the memory) are made without asking. Turning a mod off and resetting a settings file are only offered: the
 * player decides.
 *
 * Mods come from MC OS's own mods first, then Modrinth, then CurseForge. Everything here blocks: call it off the UI
 * thread.
 */
public final class CrashFixer {
    /** Something the player can choose to do (it changes their game, so it isn't done without asking). */
    public static final class Offer {
        public final String label;
        public final Problem problem;
        final ModJar mod;
        final String file;

        Offer(String label, Problem problem, ModJar mod, String file) {
            this.label = label;
            this.problem = problem;
            this.mod = mod;
            this.file = file;
        }
    }

    private final Instance instance;
    private final ProgressDialog<Void> progress;
    private List<ModJar> mods;

    /**
     * @param progress takes the download progress; it doesn't have to be shown
     */
    public CrashFixer(Instance instance, ProgressDialog<Void> progress) {
        this.instance = instance;
        this.progress = progress;
        rescan();
    }

    public List<ModJar> mods() {
        return mods;
    }

    private void rescan() {
        mods = ModJar.scan(instance.getRoot().resolve("mods"));
    }

    private ModJar find(String id) {
        if (id == null) {
            return null;
        }
        for (ModJar mod : mods) {
            if (mod.id != null && mod.id.equalsIgnoreCase(id)) {
                return mod;
            }
        }
        for (ModJar mod : mods) {
            if (mod.hasId(id)) {
                return mod;
            }
        }
        return null;
    }

    /**
     * Fixes the problem if that's safe and possible.
     *
     * @return what was done, in words for the player, or null if it couldn't be fixed without asking
     */
    public String fix(Problem problem) {
        try {
            String done = tryFix(problem);
            rescan();
            return done;
        } catch (Exception e) {
            LogManager.logStackTrace("Crash helper couldn't fix: " + problem, e);
            rescan();
            return null;
        }
    }

    private String tryFix(Problem problem) throws IOException {
        switch (problem.kind) {
            case MISSING_MOD:
                return installMod(problem.otherId, problem.otherName);
            case MOD_NEEDS_OTHER_VERSION: {
                ModJar other = find(problem.otherId);
                String done = other != null ? updateMod(other) : installMod(problem.otherId, problem.otherName);
                if (done == null && find(problem.modId) != null) {
                    done = updateMod(find(problem.modId));
                }
                return done;
            }
            case WRONG_MINECRAFT:
            case MOD_CRASHED:
                return find(problem.modId) == null ? null : updateMod(find(problem.modId));
            case INCOMPATIBLE: {
                List<String> done = new ArrayList<>();
                for (String id : Arrays.asList(problem.modId, problem.otherId)) {
                    ModJar mod = find(id);
                    String updated = mod == null ? null : updateMod(mod);
                    if (updated != null) {
                        done.add(updated);
                    }
                }
                return done.isEmpty() ? null : String.join(" ", done);
            }
            case OLD_LOADER:
                return updateLoader();
            case JAVA_TOO_OLD:
                return useJava(problem.javaVersion);
            case JAVA_TOO_NEW:
                if (instance.launcher.mcosJavaPath != null) {
                    instance.launcher.mcosJavaPath = null;
                    instance.save();
                    return "Minecraft goes back to the Java it picks itself.";
                }
                return null;
            case OUT_OF_MEMORY:
                return raiseMemory();
            case TOO_MUCH_MEMORY:
                return lowerMemory();
            default:
                return null;
        }
    }

    /**
     * @param fixed if {@link #fix(Problem)} fixed it
     * @return what the player may choose to do about the problem
     */
    public List<Offer> offers(Problem problem, boolean fixed) {
        List<Offer> offers = new ArrayList<>();
        switch (problem.kind) {
            case MISSING_MOD:
            case MOD_NEEDS_OTHER_VERSION:
            case WRONG_MINECRAFT:
            case OLD_LOADER:
            case JAVA_TOO_OLD:
                if (!fixed) {
                    addTurnOff(offers, problem, problem.modId);
                }
                break;
            case INCOMPATIBLE:
                addTurnOff(offers, problem, problem.modId);
                addTurnOff(offers, problem, problem.otherId);
                break;
            case MOD_CRASHED:
                addTurnOff(offers, problem, problem.modId);
                break;
            case BROKEN_CONFIG:
                if (Files.exists(instance.getRoot().resolve(problem.file))) {
                    offers.add(new Offer("Reset " + Paths.fileName(problem.file), problem, null, problem.file));
                }
                break;
            default:
                break;
        }
        return offers;
    }

    private void addTurnOff(List<Offer> offers, Problem problem, String id) {
        ModJar mod = find(id);
        if (mod != null && offers.stream().noneMatch(o -> o.mod != null && o.mod.path.equals(mod.path))) {
            offers.add(new Offer("Turn off " + mod.name, problem, mod, null));
        }
    }

    /**
     * Does what the player chose.
     *
     * @return what was done
     */
    public String accept(Offer offer) throws IOException {
        try {
            if (offer.mod != null) {
                return turnOff(offer.mod);
            }
            return resetConfig(offer.file);
        } finally {
            rescan();
        }
    }

    // turning off and resetting (only when the player says so)

    private DisableableMod tracked(ModJar jar) {
        for (DisableableMod mod : instance.launcher.mods) {
            if (!mod.isDisabled() && jar.fileName().equals(mod.file)) {
                return mod;
            }
        }
        return null;
    }

    String turnOff(ModJar jar) throws IOException {
        DisableableMod tracked = tracked(jar);
        if (tracked != null && tracked.disable(instance)) {
            instance.save();
        } else {
            Path disabled = instance.getRoot().resolve("disabledmods");
            Files.createDirectories(disabled);
            Path moved = disabled.resolve(jar.fileName());
            Files.move(jar.path, moved, StandardCopyOption.REPLACE_EXISTING);
            DisableableMod mod = DisableableMod.generateMod(moved.toFile(), Type.mods, false);
            instance.launcher.mods.removeIf(m -> jar.fileName().equals(m.file));
            instance.launcher.mods.add(mod);
            instance.save();
        }
        return "Turned off " + jar.name + ". You can turn it back on in the instance's mods list.";
    }

    String resetConfig(String file) throws IOException {
        Path path = instance.getRoot().resolve(file);
        Path kept = path.resolveSibling(path.getFileName() + ".broken-"
                + new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.ENGLISH).format(new Date()));
        Files.move(path, kept);
        return "Reset " + path.getFileName() + " (the old file is kept as " + kept.getFileName() + ").";
    }

    // installing and updating mods

    private String minecraft() {
        return instance.getMinecraftVersion();
    }

    private LoaderVersion loader() {
        return instance.getLoaderVersion();
    }

    /** Modrinth's and CurseForge's names for the instance's loader. */
    private List<String> loaderNames() {
        LoaderVersion loader = loader();
        if (loader == null) {
            return Collections.emptyList();
        }
        if (loader.isQuilt()) {
            return Arrays.asList("quilt", "fabric");
        }
        if (loader.isNeoForge()) {
            return Collections.singletonList("neoforge");
        }
        if (loader.isForge()) {
            return Collections.singletonList("forge");
        }
        return Collections.singletonList("fabric");
    }

    String installMod(String id, String name) throws IOException {
        if (id == null || KnownMods.isPlatform(id)) {
            return null;
        }
        String label = Problem.label(name, id);

        for (McosMod mod : McosModsApi.getModsFor(instance, "")) {
            String repoName = mod.repo.substring(mod.repo.lastIndexOf('/') + 1);
            if (KnownMods.sameMod(repoName, id, name) || KnownMods.sameMod(mod.name, id, name)) {
                McosModsApi.install(instance, mod, progress);
                return "Installed " + mod.name + " (from MC OS).";
            }
        }

        for (String slug : KnownMods.slugs(id)) {
            ModrinthProject project = ModrinthApi.getProject(slug);
            if (project != null && project.projectType == ModrinthProjectType.MOD && installFromModrinth(project)) {
                return "Installed " + project.title + " (from Modrinth).";
            }
        }
        ModrinthSearchResult search = ModrinthApi.searchModrinth(Collections.singletonList(minecraft()),
                name != null ? name : id, 0, "relevance",
                Collections.singletonList(loaderNames()), ModrinthProjectType.MOD);
        if (search != null && search.hits != null) {
            for (ModrinthSearchHit hit : search.hits) {
                if (KnownMods.sameMod(hit.slug, id, name) || KnownMods.sameMod(hit.title, id, name)) {
                    ModrinthProject project = ModrinthApi.getProject(hit.projectId);
                    if (project != null && installFromModrinth(project)) {
                        return "Installed " + project.title + " (from Modrinth).";
                    }
                }
            }
        }

        for (String slug : KnownMods.slugs(id)) {
            CurseForgeProject project = CurseForgeApi.getModBySlug(slug);
            if (project == null) {
                continue;
            }
            CurseForgeFile file = bestCurseForgeFile(project.id);
            if (file != null) {
                String before = listing();
                instance.addFileFromCurseForge(project, file, progress);
                if (!listing().equals(before)) {
                    return "Installed " + project.name + " (from CurseForge).";
                }
            }
        }
        LogManager.warn("Crash helper: no download of " + label + " for " + minecraft() + " " + loaderNames());
        return null;
    }

    /** The newest version of the project for this Minecraft version and loader, releases before betas. */
    private ModrinthVersion bestModrinthVersion(String projectId) {
        List<ModrinthVersion> versions = ModrinthApi.getVersions(projectId, minecraft(), loader());
        if (versions == null || versions.isEmpty()) {
            return null;
        }
        return versions.stream().filter(v -> v.versionType == ModrinthChannel.RELEASE).findFirst()
                .orElse(versions.get(0));
    }

    private boolean installFromModrinth(ModrinthProject project) {
        ModrinthVersion version = bestModrinthVersion(project.id);
        if (version == null || version.getPrimaryFile() == null) {
            return false;
        }
        Path file = instance.getRoot().resolve("mods").resolve(version.getPrimaryFile().filename);
        instance.addFileFromModrinth(project, version, null, Type.mods, progress);
        if (!Files.exists(file)) {
            return false;
        }
        // and what it needs in turn
        if (version.dependencies != null) {
            for (ModrinthDependency dependency : version.dependencies) {
                if (dependency.dependencyType != ModrinthDependencyType.REQUIRED || dependency.projectId == null
                        || instance.launcher.mods.stream().anyMatch(m -> m.isFromModrinth()
                                && dependency.projectId.equals(m.modrinthProject.id))) {
                    continue;
                }
                ModrinthProject needed = ModrinthApi.getProject(dependency.projectId);
                if (needed != null) {
                    ModrinthVersion neededVersion = bestModrinthVersion(needed.id);
                    if (neededVersion != null) {
                        instance.addFileFromModrinth(needed, neededVersion, null, Type.mods, progress);
                    }
                }
            }
        }
        return true;
    }

    private CurseForgeFile bestCurseForgeFile(int projectId) {
        List<CurseForgeFile> files = CurseForgeApi.getFilesForProject(projectId);
        if (files == null) {
            return null;
        }
        return files.stream().filter(f -> f.gameVersions != null && f.gameVersions.contains(minecraft())
                && f.gameVersions.stream().anyMatch(v -> loaderNames().contains(v.toLowerCase(Locale.ENGLISH))))
                .max(Comparator.comparingInt((CurseForgeFile f) -> f.isReleaseType() ? 1 : 0)
                        .thenComparingInt(f -> f.id))
                .orElse(null);
    }

    /** The files in the mods folder, to tell if something was installed. */
    private String listing() {
        try (java.util.stream.Stream<Path> files = Files.list(instance.getRoot().resolve("mods"))) {
            return files.map(p -> p.getFileName().toString()).sorted().reduce("", (a, b) -> a + "\n" + b);
        } catch (IOException e) {
            return "";
        }
    }

    /**
     * Swaps the mod for its newest build for this Minecraft version and loader, from where it came from (MC OS,
     * Modrinth, CurseForge; unknown jars are looked up on Modrinth by their hash).
     *
     * @return what was done, or null if there's nothing newer or other
     */
    String updateMod(ModJar jar) throws IOException {
        DisableableMod tracked = tracked(jar);

        if (tracked != null && tracked.mcosRepo != null) {
            for (McosMod mod : McosModsApi.getMods()) {
                if (mod.repo.equalsIgnoreCase(tracked.mcosRepo)
                        && mod.findBuild(minecraft(), McosModsApi.loadersFor(instance)) != null
                        && !mod.version.equals(tracked.mcosVersion)) {
                    McosModsApi.install(instance, mod, progress);
                    return "Updated " + jar.name + " to " + mod.version + ".";
                }
            }
        }

        ModrinthVersion current = ModrinthApi.getVersionFromSha1Hash(Hashing.sha1(jar.path).toString());
        String projectId = current != null ? current.projectId
                : tracked != null && tracked.modrinthProject != null ? tracked.modrinthProject.id : null;
        if (projectId != null) {
            ModrinthVersion best = bestModrinthVersion(projectId);
            ModrinthProject project = ModrinthApi.getProject(projectId);
            if (best != null && project != null && best.getPrimaryFile() != null
                    && (current == null || !best.id.equals(current.id))) {
                Path file = instance.getRoot().resolve("mods").resolve(best.getPrimaryFile().filename);
                instance.addFileFromModrinth(project, best, null, Type.mods, progress);
                if (Files.exists(file)) {
                    putAwayOld(jar, file);
                    return "Swapped " + jar.name + " " + jar.version + " for " + best.versionNumber
                            + ", the version made for Minecraft " + minecraft() + ".";
                }
            }
        }

        if (tracked != null && tracked.curseForgeProjectId != null) {
            CurseForgeFile best = bestCurseForgeFile(tracked.curseForgeProjectId);
            CurseForgeProject project = Optional.ofNullable(tracked.curseForgeProject)
                    .orElseGet(() -> CurseForgeApi.getProjectById(tracked.curseForgeProjectId));
            if (best != null && project != null && !Integer.valueOf(best.id).equals(tracked.curseForgeFileId)) {
                instance.addFileFromCurseForge(project, best, progress);
                Path file = instance.getRoot().resolve("mods").resolve(best.fileName);
                if (Files.exists(file)) {
                    putAwayOld(jar, file);
                    return "Swapped " + jar.name + " " + jar.version + " for " + best.displayName + ".";
                }
            }
        }
        return null;
    }

    /** After an update: the old jar, if it's still there, goes to disabledmods (kept, but not loaded). */
    private void putAwayOld(ModJar old, Path replacement) throws IOException {
        if (!Files.exists(old.path) || old.path.equals(replacement)) {
            return;
        }
        turnOff(old);
    }

    // loader, Java and memory

    String updateLoader() {
        LoaderVersion loader = loader();
        if (loader == null || !(loader.isFabric() || loader.isQuilt())) {
            return null;
        }
        String url = loader.isFabric() ? "https://meta.fabricmc.net/v2/versions/loader"
                : "https://meta.quiltmc.org/v3/versions/loader";
        JsonArray versions = NetworkClient.get(url, JsonArray.class);
        if (versions == null) {
            return null;
        }
        String newest = null;
        for (JsonElement element : versions) {
            JsonObject version = element.getAsJsonObject();
            String number = version.get("version").getAsString();
            boolean stable = version.has("stable") ? version.get("stable").getAsBoolean()
                    : !number.contains("beta") && !number.contains("pre");
            if (stable) {
                newest = number;
                break;
            }
        }
        if (newest == null || compareVersions(newest, loader.version) <= 0) {
            return null;
        }
        String old = loader.version;
        loader.version = newest;
        loader.rawVersion = newest;
        instance.save();
        return "Updated " + (loader.isFabric() ? "Fabric" : "Quilt") + " Loader from " + old + " to " + newest + ".";
    }

    static int compareVersions(String a, String b) {
        String[] x = a.split("[.+\\-]");
        String[] y = b.split("[.+\\-]");
        for (int i = 0; i < Math.max(x.length, y.length); i++) {
            int p = i < x.length && x[i].matches("\\d+") ? Integer.parseInt(x[i]) : 0;
            int q = i < y.length && y[i].matches("\\d+") ? Integer.parseInt(y[i]) : 0;
            if (p != q) {
                return Integer.compare(p, q);
            }
        }
        return 0;
    }

    String useJava(int major) throws IOException {
        if (major <= 0) {
            // Prism picks the Java Minecraft asks for; a Java chosen earlier may be the wrong one
            if (instance.launcher.mcosJavaPath != null) {
                instance.launcher.mcosJavaPath = null;
                instance.save();
                return "Minecraft goes back to the Java it picks itself.";
            }
            return null;
        }
        Path java = JavaFinder.find(major);
        String how = "";
        if (java == null) {
            java = JavaFinder.download(major, progress);
            how = " (downloaded)";
        }
        if (java == null) {
            return null;
        }
        instance.launcher.mcosJavaPath = java.toString();
        instance.save();
        return "Minecraft now runs on Java " + JavaFinder.majorOf(java) + how + ".";
    }

    private int memory() {
        return Optional.ofNullable(instance.launcher.maximumMemory).orElse(App.settings.maximumMemory);
    }

    String raiseMemory() {
        int current = memory();
        int system = OS.getSystemRam();
        int target = roundUp(Math.max(current + 1024, current * 3 / 2));
        if (system > 0) {
            int most = Math.max(system / 2, system - 2048);
            target = Math.min(target, most - most % 512);
        }
        if (target <= current) {
            return null;
        }
        instance.launcher.maximumMemory = target;
        instance.save();
        return "Minecraft now gets " + gigabytes(target) + " of memory (it had " + gigabytes(current) + ").";
    }

    String lowerMemory() {
        int current = memory();
        int target = OS.getSafeMaximumRam();
        if (target <= 0 || target >= current) {
            target = current / 2;
        }
        target = Math.max(1024, target - target % 512);
        if (target >= current) {
            return null;
        }
        instance.launcher.maximumMemory = target;
        instance.save();
        return "Minecraft now gets " + gigabytes(target) + " of memory (it asked for " + gigabytes(current) + ").";
    }

    private static int roundUp(int megabytes) {
        return (megabytes + 511) / 512 * 512;
    }

    static String gigabytes(int megabytes) {
        double gb = megabytes / 1024.0;
        return (gb == Math.floor(gb) ? String.valueOf((int) gb) : String.format(Locale.ENGLISH, "%.1f", gb)) + " GB";
    }

    /** File names of paths written with / in the logs. */
    private static final class Paths {
        static String fileName(String path) {
            return path.substring(path.lastIndexOf('/') + 1);
        }
    }
}
