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

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * MC OS crash helper: mod ids whose name or download page can't be guessed from the id.
 */
final class KnownMods {
    private static final Map<String, String> NAMES = new HashMap<>();
    /** Mod id to Modrinth/CurseForge slug. */
    private static final Map<String, String> SLUGS = new HashMap<>();

    static {
        add("minecraft", "Minecraft", null);
        add("java", "Java", null);
        add("fabricloader", "Fabric Loader", null);
        add("fabric-loader", "Fabric Loader", null);
        add("quilt_loader", "Quilt Loader", null);
        add("forge", "Forge", null);
        add("neoforge", "NeoForge", null);
        add("fabric", "Fabric API", "fabric-api");
        add("fabric-api", "Fabric API", "fabric-api");
        add("fabric-api-base", "Fabric API", "fabric-api");
        add("fabric_api", "Fabric API", "fabric-api");
        add("quilted_fabric_api", "Quilted Fabric API", "qsl");
        add("qsl", "Quilted Fabric API", "qsl");
        add("fabric-language-kotlin", "Fabric Language Kotlin", "fabric-language-kotlin");
        add("kotlinforforge", "Kotlin for Forge", "kotlin-for-forge");
        add("cloth-config", "Cloth Config", "cloth-config");
        add("cloth-config2", "Cloth Config", "cloth-config");
        add("cloth_config", "Cloth Config", "cloth-config");
        add("modmenu", "Mod Menu", "modmenu");
        add("architectury", "Architectury API", "architectury-api");
        add("yet_another_config_lib_v3", "YetAnotherConfigLib", "yacl");
        add("yet-another-config-lib", "YetAnotherConfigLib", "yacl");
        add("yacl", "YetAnotherConfigLib", "yacl");
        add("owo", "oωo", "owo-lib");
        add("owo-lib", "oωo", "owo-lib");
        add("geckolib", "GeckoLib", "geckolib");
        add("forgeconfigapiport", "Forge Config API Port", "forge-config-api-port");
        add("puzzleslib", "Puzzles Lib", "puzzles-lib");
        add("balm", "Balm", "balm");
        add("trinkets", "Trinkets", "trinkets");
        add("accessories", "Accessories", "accessories");
        add("cardinal-components", "Cardinal Components API", "cardinal-components-api");
        add("cardinal-components-base", "Cardinal Components API", "cardinal-components-api");
        add("resourcefullib", "Resourceful Lib", "resourceful-lib");
        add("resourcefulconfig", "Resourceful Config", "resourceful-config");
        add("terrablender", "TerraBlender", "terrablender");
        add("collective", "Collective", "collective");
        add("creativecore", "CreativeCore", "creativecore");
        add("sodium", "Sodium", "sodium");
        add("iris", "Iris Shaders", "iris");
        add("lithium", "Lithium", "lithium");
        add("indium", "Indium", "indium");
        add("bookshelf", "Bookshelf", "bookshelf-lib");
        add("supermartijn642corelib", "SuperMartijn642's Core Lib", "supermartijn642s-core-lib");
        add("supermartijn642configlib", "SuperMartijn642's Config Lib", "supermartijn642s-config-lib");
        add("libipn", "libIPN", "libipn");
        add("placeholder-api", "Text Placeholder API", "placeholder-api");
        add("lithostitched", "Lithostitched", "lithostitched");
        add("moonlight", "Moonlight Lib", "moonlight");
        add("citresewn", "CIT Resewn", "cit-resewn");
        add("entity_model_features", "Entity Model Features", "entity-model-features");
        add("entity_texture_features", "Entity Texture Features", "entitytexturefeatures");
        add("cicada", "CICADA", "cicada");
        add("midnightlib", "MidnightLib", "midnightlib");
        add("prism", "Prism", "prism-lib");
        add("ftblibrary", "FTB Library", "ftb-library");
        add("jei", "Just Enough Items", "jei");
        add("rei", "Roughly Enough Items", "rei");
        add("roughlyenoughitems", "Roughly Enough Items", "rei");
        add("emi", "EMI", "emi");
        add("multikeybinds", "Multi Keybinds", null);
    }

    private KnownMods() {
    }

    private static void add(String id, String name, String slug) {
        NAMES.put(id, name);
        if (slug != null) {
            SLUGS.put(id, slug);
        }
    }

    static String name(String id) {
        return id == null ? null : NAMES.get(id.toLowerCase(Locale.ENGLISH));
    }

    /** @return the loader's own ids (Minecraft, Java and loaders), which can't be installed as a mod */
    static boolean isPlatform(String id) {
        String lower = id == null ? "" : id.toLowerCase(Locale.ENGLISH);
        return lower.equals("minecraft") || lower.equals("java") || isLoader(lower);
    }

    static boolean isLoader(String id) {
        String lower = id == null ? "" : id.toLowerCase(Locale.ENGLISH);
        return lower.equals("fabricloader") || lower.equals("fabric-loader") || lower.equals("quilt_loader")
                || lower.equals("forge") || lower.equals("neoforge") || lower.equals("fml")
                || lower.equals("javafml");
    }

    /**
     * @return the slugs to try on Modrinth and CurseForge, best first
     */
    static List<String> slugs(String id) {
        List<String> slugs = new ArrayList<>();
        String lower = id.toLowerCase(Locale.ENGLISH);
        if (SLUGS.containsKey(lower)) {
            slugs.add(SLUGS.get(lower));
        }
        for (String slug : new String[] { lower, lower.replace('_', '-'), lower.replace("_", "") }) {
            if (!slugs.contains(slug)) {
                slugs.add(slug);
            }
        }
        return slugs;
    }

    /** Letters and digits only, for comparing names that are written differently. */
    static String simple(String text) {
        return text == null ? "" : text.toLowerCase(Locale.ENGLISH).replaceAll("[^a-z0-9]", "");
    }

    /**
     * @return if a project called this is most likely the mod with this id or name (allowing for "api" and "lib" that
     *         projects often add to the name)
     */
    static boolean sameMod(String projectSlugOrTitle, String id, String name) {
        String project = strip(simple(projectSlugOrTitle));
        if (project.isEmpty()) {
            return false;
        }
        return project.equals(strip(simple(id))) || (name != null && project.equals(strip(simple(name))));
    }

    private static String strip(String simple) {
        return simple.replaceAll("(api|lib|library|mod|forge|fabric|quilt)$", "");
    }
}
