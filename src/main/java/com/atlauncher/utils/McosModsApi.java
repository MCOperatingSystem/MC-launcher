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
package com.atlauncher.utils;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.function.Function;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

import org.mini2Dx.gettext.GetText;

import com.atlauncher.App;
import com.atlauncher.FileSystem;
import com.atlauncher.Network;
import com.atlauncher.data.DisableableMod;
import com.atlauncher.data.ModManagement;
import com.atlauncher.data.Type;
import com.atlauncher.data.mcos.McosMod;
import com.atlauncher.data.minecraft.loaders.LoaderVersion;
import com.atlauncher.data.modrinth.ModrinthProject;
import com.atlauncher.data.modrinth.ModrinthVersion;
import com.atlauncher.gui.dialogs.ProgressDialog;
import com.atlauncher.managers.ConfigManager;
import com.atlauncher.managers.DialogManager;
import com.atlauncher.managers.LogManager;
import com.atlauncher.network.NetworkClient;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;

import okhttp3.CacheControl;
import okhttp3.Headers;

/**
 * MC OS: mods released on github.com/MCOperatingSystem, the same organisation the MC OS Store reads apps from.
 *
 * A repository is a mod when it has the topic "minecraft-mod", or its newest release has .jar files and no
 * package (repositories with an .rpm, .deb or Arch package are apps for the store). The topic "mcos-hidden" hides a
 * repository.
 *
 * Which jar is for which Minecraft version and loader comes from the release's builds.json:
 *
 * <pre>
 * {"mod_version": "1.2.0", "builds": [{"minecraft": "1.21.1", "loader": "fabric",
 *   "files": [{"name": "my-mod-1.2.0+1.21.1-fabric.jar", "sha512": "..."}], "modrinth_requires": ["P7dR8mSH"]}]}
 * </pre>
 *
 * Without builds.json the jar names are read instead: NAME-VERSION+MINECRAFT-LOADER.jar.
 */
public class McosModsApi {
    public static final String ORGANISATION = "MCOperatingSystem";
    private static final String API = "https://api.github.com";
    // the MC OS Store's list of the organisation's apps and mods (Kinggregv2/MCOS-store, .github/workflows/index.yml)
    static final String INDEX_URL = "https://raw.githubusercontent.com/Kinggregv2/MCOS-store/index/index.json";
    private static final Pattern JAR_NAME = Pattern.compile("^.+?-[^-+]+\\+(.+)-([A-Za-z]+)\\.jar$");
    private static final String[] COVER_NAMES = { "cover image", "cover-image", "cover_image", "coverimage" };
    private static final String[] COVER_EXTENSIONS = { ".png", ".jpg", ".jpeg", ".webp" };

    // the store's list is kept for 2 minutes (it's refreshed within about 2 minutes of a new release, and
    // raw.githubusercontent.com has no limit); a list from GitHub's API (the fallback, 60 requests an hour) is
    // kept for 10. The HTTP cache turns repeat requests into "not modified" answers, which don't count
    private static List<McosMod> cachedMods = null;
    private static long cachedAt = 0;
    private static long cacheMillis = 0;
    private static final long INDEX_CACHE_MILLIS = 2 * 60 * 1000;
    private static final long API_CACHE_MILLIS = 10 * 60 * 1000;

    private static Headers headers() {
        return Headers.of("Accept", "application/vnd.github+json", "X-GitHub-Api-Version", "2022-11-28");
    }

    private static <T> T get(String url, Class<T> tClass) {
        return NetworkClient.getCached(url, headers(), tClass, new CacheControl.Builder().build());
    }

    /**
     * @return every mod in the organisation, or an empty list when GitHub can't be reached
     */
    public static synchronized List<McosMod> getMods() {
        if (cachedMods != null && System.currentTimeMillis() - cachedAt < cacheMillis) {
            return cachedMods;
        }

        List<McosMod> mods = fromIndex();
        long keepFor = INDEX_CACHE_MILLIS;
        if (mods == null) {
            mods = fromApi();
            keepFor = API_CACHE_MILLIS;
        }
        if (mods == null) {
            return cachedMods != null ? cachedMods : new ArrayList<>(); // offline or rate limited
        }

        mods.sort((a, b) -> a.name.compareToIgnoreCase(b.name));
        cachedMods = Collections.unmodifiableList(mods);
        cachedAt = System.currentTimeMillis();
        cacheMillis = keepFor;
        return cachedMods;
    }

    /**
     * The quick way: the MC OS Store's list of the organisation, one file made every 10 minutes by the store's CI
     * (with each mod's release and builds.json in it). raw.githubusercontent.com has no 60-an-hour limit.
     *
     * @return the mods, or null when the file can't be had
     */
    static List<McosMod> fromIndex() {
        JsonObject index = NetworkClient.getCached(INDEX_URL, JsonObject.class,
                new CacheControl.Builder().noCache().build());
        if (index == null || !index.has("mods") || !index.get("mods").isJsonArray()) {
            return null;
        }

        List<JsonObject> items = new ArrayList<>();
        for (String key : new String[] { "mods", "launcher_mods" }) {
            if (index.has(key) && index.get(key).isJsonArray()) {
                index.getAsJsonArray(key).forEach(e -> {
                    if (e.isJsonObject()) {
                        items.add(e.getAsJsonObject());
                    }
                });
            }
        }

        return parallel(items, item -> {
            JsonObject release = item.has("release") && item.get("release").isJsonObject()
                    ? item.getAsJsonObject("release")
                    : null;
            if (release == null || !release.has("assets")
                    || strings(item.getAsJsonArray("topics")).contains("mcos-hidden")) {
                return null;
            }
            JsonObject buildsJson = null;
            if (item.has("builds_json") && item.get("builds_json").isJsonObject()
                    && Objects.equals(string(item, "builds_tag"), string(release, "tag_name"))) {
                buildsJson = item.getAsJsonObject("builds_json");
            } else {
                buildsJson = downloadBuildsJson(release); // made before the newest release
            }
            McosMod mod = fromRelease(item, release, buildsJson);
            if (mod.builds.isEmpty()) {
                return null;
            }
            mod.coverUrl = string(item, "cover_url");
            return mod;
        });
    }

    /**
     * The slow way, when the store's list can't be had: GitHub's API, a few questions for each repository (asked at
     * the same time).
     *
     * @return the mods, or null when GitHub can't be reached
     */
    static List<McosMod> fromApi() {
        List<JsonObject> repos = new ArrayList<>();
        for (int page = 1; page <= 10; page++) {
            JsonArray pageOfRepos = get(String.format("%s/orgs/%s/repos?per_page=100&page=%d", API, ORGANISATION,
                    page), JsonArray.class);
            if (pageOfRepos == null) {
                if (page == 1) {
                    return null;
                }
                break;
            }
            pageOfRepos.forEach(r -> repos.add(r.getAsJsonObject()));
            if (pageOfRepos.size() < 100) {
                break;
            }
        }

        return parallel(repos, repo -> {
            List<String> topics = strings(repo.getAsJsonArray("topics"));
            if (bool(repo, "archived") || bool(repo, "disabled") || topics.contains("mcos-hidden")) {
                return null;
            }

            String fullName = string(repo, "full_name");
            JsonObject release = get(String.format("%s/repos/%s/releases/latest", API, fullName), JsonObject.class);
            if (release == null || !isMod(release, topics)) {
                return null;
            }

            McosMod mod = fromRelease(repo, release, downloadBuildsJson(release));
            if (mod.builds.isEmpty()) {
                return null;
            }

            JsonArray files = get(String.format("%s/repos/%s/contents", API, fullName), JsonArray.class);
            mod.coverUrl = findCover(files);
            return mod;
        });
    }

    private static JsonObject downloadBuildsJson(JsonObject release) {
        for (JsonElement asset : release.getAsJsonArray("assets")) {
            if ("builds.json".equals(string(asset.getAsJsonObject(), "name"))) {
                return get(string(asset.getAsJsonObject(), "browser_download_url"), JsonObject.class);
            }
        }
        return null;
    }

    /**
     * Runs work for every item at the same time (a few at once) and keeps the answers that aren't null, in order.
     */
    static <T> List<McosMod> parallel(List<T> items, Function<T, McosMod> work) {
        List<McosMod> mods = new ArrayList<>();
        if (items.isEmpty()) {
            return mods;
        }
        ExecutorService pool = Executors.newFixedThreadPool(Math.min(8, items.size()));
        try {
            List<Future<McosMod>> futures = new ArrayList<>();
            for (T item : items) {
                futures.add(pool.submit(() -> {
                    try {
                        return work.apply(item);
                    } catch (RuntimeException e) {
                        LogManager.logStackTrace("Failed to read an MC OS mod", e); // one odd repo mustn't hide the rest
                        return null;
                    }
                }));
            }
            for (Future<McosMod> future : futures) {
                try {
                    McosMod mod = future.get();
                    if (mod != null) {
                        mods.add(mod);
                    }
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    break;
                } catch (ExecutionException e) {
                    LogManager.logStackTrace(e);
                }
            }
        } finally {
            pool.shutdownNow();
        }
        return mods;
    }

    /**
     * @return the mods that have a build for this Minecraft version and loader, matching the search
     */
    public static List<McosMod> getModsFor(ModManagement instanceOrServer, String query) {
        List<String> loaders = loadersFor(instanceOrServer);
        String search = query == null ? "" : query.trim().toLowerCase(Locale.ENGLISH);
        return getMods().stream()
                .filter(m -> m.findBuild(instanceOrServer.getMinecraftVersion(), loaders) != null)
                .filter(m -> search.isEmpty() || m.name.toLowerCase(Locale.ENGLISH).contains(search)
                        || (m.description != null && m.description.toLowerCase(Locale.ENGLISH).contains(search)))
                .collect(Collectors.toList());
    }

    static boolean isMod(JsonObject release, List<String> topics) {
        if (topics.contains("minecraft-mod")) {
            return true;
        }
        boolean hasJar = false;
        for (JsonElement asset : release.getAsJsonArray("assets")) {
            String name = string(asset.getAsJsonObject(), "name").toLowerCase(Locale.ENGLISH);
            if (name.endsWith(".rpm") || name.endsWith(".deb") || name.matches(".*\\.pkg\\.tar\\.(zst|xz|gz)$")) {
                return false; // a package: an app for the MC OS Store
            }
            hasJar |= name.endsWith(".jar");
        }
        return hasJar;
    }

    static McosMod fromRelease(JsonObject repo, JsonObject release, JsonObject buildsJson) {
        McosMod mod = new McosMod();
        mod.repo = string(repo, "full_name");
        mod.name = string(repo, "name");
        mod.description = string(repo, "description");
        mod.url = string(repo, "html_url");
        mod.version = string(release, "tag_name");

        Map<String, JsonObject> assets = new HashMap<>();
        for (JsonElement asset : release.getAsJsonArray("assets")) {
            assets.put(string(asset.getAsJsonObject(), "name"), asset.getAsJsonObject());
        }

        if (buildsJson != null && buildsJson.has("builds")) {
            for (JsonElement element : buildsJson.getAsJsonArray("builds")) {
                JsonObject json = element.getAsJsonObject();
                McosMod.Build build = new McosMod.Build();
                build.minecraft = string(json, "minecraft");
                build.loader = string(json, "loader").toLowerCase(Locale.ENGLISH);
                for (JsonElement fileElement : json.getAsJsonArray("files")) {
                    JsonObject fileJson = fileElement.getAsJsonObject();
                    JsonObject asset = assets.get(string(fileJson, "name"));
                    if (asset == null) {
                        continue; // listed but not uploaded
                    }
                    McosMod.File file = file(asset);
                    file.sha512 = string(fileJson, "sha512");
                    build.files.add(file);
                }
                build.modrinthRequires.addAll(strings(json.getAsJsonArray("modrinth_requires")));
                if (!build.files.isEmpty() && build.minecraft != null) {
                    mod.builds.add(build);
                }
            }
            return mod;
        }

        // no builds.json: NAME-VERSION+MINECRAFT-LOADER.jar
        Map<String, McosMod.Build> builds = new LinkedHashMap<>();
        for (JsonObject asset : assets.values()) {
            Matcher matcher = JAR_NAME.matcher(string(asset, "name"));
            if (!matcher.matches()) {
                continue;
            }
            String loader = matcher.group(2).toLowerCase(Locale.ENGLISH);
            McosMod.Build build = builds.computeIfAbsent(matcher.group(1) + "|" + loader, k -> {
                McosMod.Build b = new McosMod.Build();
                b.minecraft = matcher.group(1);
                b.loader = loader;
                return b;
            });
            build.files.add(file(asset));
        }
        mod.builds.addAll(builds.values());
        return mod;
    }

    static String findCover(JsonArray files) {
        if (files == null) {
            return null;
        }
        for (JsonElement element : files) {
            JsonObject file = element.getAsJsonObject();
            String name = string(file, "name");
            if (name == null || !"file".equals(string(file, "type"))) {
                continue;
            }
            String lower = name.toLowerCase(Locale.ENGLISH);
            for (String cover : COVER_NAMES) {
                for (String extension : COVER_EXTENSIONS) {
                    if (lower.equals(cover + extension)) {
                        return string(file, "download_url");
                    }
                }
            }
        }
        return null;
    }

    /**
     * @return the loader names (as builds.json writes them) the instance can run, best first
     */
    public static List<String> loadersFor(ModManagement instanceOrServer) {
        LoaderVersion loader = instanceOrServer.getLoaderVersion();
        List<String> loaders = new ArrayList<>();
        if (loader == null) {
            return loaders;
        }
        if (loader.isQuilt()) {
            loaders.add("quilt");
            loaders.add("fabric");
        } else if (loader.isLegacyFabric()) {
            loaders.add("legacyfabric");
            loaders.add("legacy-fabric");
            loaders.add("legacy_fabric");
        } else if (loader.isFabric()) {
            loaders.add("fabric");
        } else if (loader.isNeoForge()) {
            loaders.add("neoforge");
            List<String> forgeCompatible = ConfigManager
                    .getConfigItem("loaders.neoforge.forgeCompatibleMinecraftVersions", new ArrayList<>());
            if (forgeCompatible.contains(instanceOrServer.getMinecraftVersion())) {
                loaders.add("forge");
            }
        } else if (loader.isForge()) {
            loaders.add("forge");
        }
        if (instanceOrServer.isForgeLikeAndHasInstalledSinytraConnector()) {
            loaders.add("fabric");
        }
        return loaders;
    }

    public static boolean isInstalled(ModManagement instanceOrServer, McosMod mod) {
        return instanceOrServer.getMods().stream().anyMatch(m -> mod.repo.equalsIgnoreCase(m.mcosRepo));
    }

    public static boolean hasUpdate(ModManagement instanceOrServer, McosMod mod) {
        return instanceOrServer.getMods().stream()
                .anyMatch(m -> mod.repo.equalsIgnoreCase(m.mcosRepo) && !mod.version.equals(m.mcosVersion));
    }

    /**
     * Installs (or updates to) the build of the mod for the instance: its jars, and the Modrinth mods it needs that
     * aren't installed yet.
     */
    public static void install(ModManagement instanceOrServer, McosMod mod, ProgressDialog<Void> dialog) {
        McosMod.Build build = mod.findBuild(instanceOrServer.getMinecraftVersion(), loadersFor(instanceOrServer));
        if (build == null) {
            return;
        }

        Path modsFolder = instanceOrServer.getRoot().resolve("mods");
        List<DisableableMod> added = new ArrayList<>();
        for (McosMod.File file : build.files) {
            Path finalLocation = modsFolder.resolve(file.name);
            com.atlauncher.network.Download download = com.atlauncher.network.Download.build().setUrl(file.url)
                    .downloadTo(FileSystem.DOWNLOADS.resolve(file.name)).copyTo(finalLocation)
                    .withHttpClient(Network.createProgressClient(dialog));
            if (file.sha512 != null && !file.sha512.isEmpty()) {
                download = download.hash(file.sha512);
            }
            if (file.size != null && file.size > 0) {
                dialog.setTotalBytes(file.size);
                download = download.size(file.size);
            }

            try {
                if (Files.exists(finalLocation)) {
                    FileUtils.delete(finalLocation);
                }
                if (download.needToDownload()) {
                    download.downloadFile();
                } else {
                    download.copy();
                }
            } catch (IOException e) {
                LogManager.logStackTrace(e);
                DialogManager.okDialog().setType(DialogManager.ERROR).setTitle(GetText.tr("Failed to download"))
                        // #. {0} is the name of a file
                        .setContent(GetText.tr("Failed to download {0}. Please try again later.", file.name))
                        .show();
                added.forEach(m -> Utils.delete(m.getFile(instanceOrServer)));
                return;
            }

            DisableableMod dm = new DisableableMod(mod.name, mod.version, true, file.name, Type.mods, null,
                    mod.description, false, true);
            dm.mcosRepo = mod.repo;
            dm.mcosVersion = mod.version;
            added.add(dm);
        }

        // swap the old version for the new one
        List<DisableableMod> old = instanceOrServer.getMods().stream()
                .filter(m -> mod.repo.equalsIgnoreCase(m.mcosRepo)).collect(Collectors.toList());
        for (DisableableMod oldMod : old) {
            boolean replaced = added.stream().anyMatch(a -> a.file.equals(oldMod.file));
            instanceOrServer.getMods().remove(oldMod);
            if (!replaced) {
                Utils.delete(oldMod.getFile(instanceOrServer));
            }
        }
        instanceOrServer.addMods(added);
        instanceOrServer.save();

        for (String projectId : build.modrinthRequires) {
            boolean installed = instanceOrServer.getMods().stream()
                    .anyMatch(m -> m.isFromModrinth() && m.modrinthProject.id.equalsIgnoreCase(projectId));
            if (installed) {
                continue;
            }
            ModrinthProject project = ModrinthApi.getProject(projectId);
            List<ModrinthVersion> versions = ModrinthApi.getVersions(projectId,
                    instanceOrServer.getMinecraftVersion(), instanceOrServer.getLoaderVersion());
            if (project != null && versions != null && !versions.isEmpty()) {
                instanceOrServer.addFileFromModrinth(project, versions.get(0), null, Type.mods, dialog);
            }
        }

        // #. {0} is the name of a mod that was installed
        App.TOASTER.pop(GetText.tr("{0} Installed", mod.name));
    }

    public static void remove(ModManagement instanceOrServer, McosMod mod) {
        instanceOrServer.getMods().stream().filter(m -> mod.repo.equalsIgnoreCase(m.mcosRepo))
                .collect(Collectors.toList()).forEach(instanceOrServer::removeMod);
    }

    private static McosMod.File file(JsonObject asset) {
        McosMod.File file = new McosMod.File();
        file.name = string(asset, "name");
        file.url = string(asset, "browser_download_url");
        file.size = asset.has("size") && !asset.get("size").isJsonNull() ? asset.get("size").getAsLong() : null;
        return file;
    }

    private static String string(JsonObject json, String key) {
        return json != null && json.has(key) && !json.get(key).isJsonNull() ? json.get(key).getAsString() : null;
    }

    private static boolean bool(JsonObject json, String key) {
        return json.has(key) && !json.get(key).isJsonNull() && json.get(key).getAsBoolean();
    }

    private static List<String> strings(JsonArray array) {
        List<String> list = new ArrayList<>();
        if (array != null) {
            array.forEach(e -> list.add(e.getAsString()));
        }
        return list;
    }
}
