#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes the launcher's Android app out of Amethyst (which plays Minecraft: Java Edition on phones), the MCOS
phone kit (the window and Python) and this folder:   prepare.py AMETHYST KIT VERSION
Then: gradle -p AMETHYST :app_pojavlauncher:assembleRelease"""

import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

amethyst, kit, version = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3]
here = Path(__file__).resolve().parent
phone = here.parent
app = amethyst / "app_pojavlauncher"
main = app / "src/main"
info = json.loads((phone / "app.json").read_text())
code = [int(n) for n in version.split(".")]
code = code[0] * 1000000 + code[1] * 1000 + code[2]


def change(file, *pairs):
    """Replaces text that has to be there: a newer Amethyst that differs is noticed here, not on a phone."""
    text = file.read_text()
    for old, new in pairs:
        if old not in text:
            sys.exit(f"{file}: doesn't have\n{old}")
        text = text.replace(old, new, 1)
    file.write_text(text)


# ---- what the app brings (like the kit's own app/build.gradle.kts does it) ----
gen = app / "mcos"
shutil.rmtree(gen, ignore_errors=True)
web = gen / "assets/web"
shutil.copytree(kit / "web", web / "kit")
for f in (*phone.glob("*.js"), *phone.glob("*.css")):
    shutil.copy(f, web)
with zipfile.ZipFile(gen / "assets/data.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for folder, name in info["data"].items():
        base = (phone / folder).resolve()
        for f in sorted(base.rglob("*")):
            if f.is_file():
                z.write(f, f"{name}/{f.relative_to(base)}")
python = gen / "python"
shutil.copytree(kit / "python", python, ignore=shutil.ignore_patterns("__pycache__"))
shutil.copy(phone / "phone_app.py", python)
for p in info["python"]:
    p = (phone / p).resolve()
    shutil.copytree(p, python / p.name, ignore=shutil.ignore_patterns("__pycache__", "ui"))
shutil.copytree(kit / "app/src/main/res", gen / "res")
(gen / "res/drawable-nodpi").mkdir()
shutil.copy(phone / "icon.png", gen / "res/drawable-nodpi/app_icon.png")
shutil.copytree(here / "kotlin", gen / "kotlin")
to = gen / "kotlin/org/mcos/kit"
to.mkdir(parents=True)
for f in (kit / "app/src/main/kotlin/org/mcos/kit").glob("*.kt"):
    text = f.read_text().replace("package org.mcos.kit\n", "package org.mcos.kit\n\nimport net.kdt.pojavlaunch.BuildConfig\nimport net.kdt.pojavlaunch.R\n", 1)
    if f.name == "App.kt":
        assert "class App : Application()" in text
        text = text.replace("class App : Application()", "class App : net.kdt.pojavlaunch.PojavApplication()")
    (to / f.name).write_text(text)
shutil.copy(here / "java/ExitActivity.java", main / "java/net/kdt/pojavlaunch/ExitActivity.java")

# ---- the build ----
change(amethyst / "settings.gradle", ("        gradlePluginPortal()\n", "        gradlePluginPortal()\n        mavenCentral()\n"))
change(amethyst / "gradle.properties", ("android.builtInKotlin=false", "android.builtInKotlin=true"))
gradle = app / "build.gradle"
change(gradle,
       ("    id 'com.android.application' version '9.3.1'\n", "    id 'com.android.application' version '9.3.1'\n    id 'com.chaquo.python' version '17.2.0'\n"),
       ('applicationId "org.angelauramc.amethyst"', f'applicationId "{info["id"]}"'),
       ("minSdkVersion 21", "minSdkVersion 29"),
       ("versionCode 10000000", f"versionCode {code}"),
       ("versionName getVersionName()", f"""versionName "{version}"
        ndk {{ abiFilters 'arm64-v8a', 'x86_64' }}
        buildConfigField 'String', 'APP_NAME', '"{info["name"]}"'
        buildConfigField 'String', 'SERVICE', '""'
        buildConfigField 'boolean', 'SCENE', 'false'"""),
       ('storeFile file("aamc_upload.jks")\n            storePassword System.getenv("GPLAY_KEYSTORE_PASSWORD")\n            keyAlias "android_github_release"\n'
        '            keyPassword System.getenv("GPLAY_KEYSTORE_PASSWORD")',
        # the key every MCOS app for Android is signed with (see the kit)
        f'storeFile file(System.getenv("ANDROID_KEYSTORE_FILE") ?: "{kit.parent}/android/release-key.jks")\n'
        '            storePassword System.getenv("ANDROID_KEYSTORE_PASSWORD") ?: "server-link-public"\n'
        '            keyAlias System.getenv("ANDROID_KEY_ALIAS") ?: "server-link"\n'
        '            keyPassword System.getenv("ANDROID_KEYSTORE_PASSWORD") ?: "server-link-public"'),
       ("sourceCompatibility JavaVersion.VERSION_1_8\n        targetCompatibility JavaVersion.VERSION_1_8",
        "sourceCompatibility JavaVersion.VERSION_17\n        targetCompatibility JavaVersion.VERSION_17"),
       ("    ndkVersion = ", """    sourceSets {
        main {
            assets.srcDir 'mcos/assets'
            res.srcDir 'mcos/res'
            kotlin.srcDir 'mcos/kotlin'
        }
    }
    androidResources { noCompress += ['zip', 'png'] }

    ndkVersion = """),
       ("\ndependencies {\n", """
chaquopy {
    defaultConfig { version = "3.13" }
    sourceSets { getByName("main") { setSrcDirs(["mcos/python"]) } }
}

dependencies {
    implementation 'androidx.core:core-ktx:1.15.0'
    implementation 'androidx.activity:activity-ktx:1.9.3'
"""))
text = gradle.read_text()
for old, new in (('"Amethyst"', f'"{info["name"]}"'), ("org.angelauramc.amethyst.scoped", info["id"] + ".scoped"), ("'org.angelauramc.amethyst'", f"'{info['id']}'")):
    text = text.replace(old, new)
gradle.write_text(text)

# ---- Amethyst itself ----
java = main / "java/net/kdt/pojavlaunch"
change(java / "Tools.java",
       # inside the app: faster than the shared storage, and packs can share folders through links there
       ("    private static File getPojavStorageRoot(Context ctx) {\n", """    private static File getPojavStorageRoot(Context ctx) {
        File own = new File(ctx.getFilesDir(), "minecraft");
        own.mkdirs();
        if(own.isDirectory()) return own;
"""),
       ("    public static boolean checkStorageRoot(Context context) {\n", "    public static boolean checkStorageRoot(Context context) {\n        if(getPojavStorageRoot(context).isDirectory()) return true;\n"))
change(java / "FatalErrorActivity.java", ("LauncherActivity.class", "org.mcos.kit.MainActivity.class"))
change(java / "PojavApplication.java", ("Amethyst crash report", f"{info['name']} crash report"))
for f in main.glob("res/values*/strings.xml"):
    f.write_text(re.sub(r"(>[^<]*)Amethyst([^<]*<)", rf"\g<1>{info['name']}\g<2>", f.read_text()))
drop = re.search(r"            <intent-filter>\n\s*<action android:name=\"android.intent.action.MAIN\" />.*?</intent-filter>\n", (main / "AndroidManifest.xml").read_text(), re.S)
change(main / "AndroidManifest.xml",
       (drop.group(0), ""),
       ('android:name=".PojavApplication"', 'android:name="org.mcos.kit.App"'),
       ('android:icon="@mipmap/ic_launcher"', 'android:icon="@mipmap/icon"'),
       ('android:roundIcon="@mipmap/ic_launcher_round"', 'android:largeHeap="true"'),
       ('    <uses-permission android:name="android.permission.VIBRATE" />', '    <uses-permission android:name="android.permission.VIBRATE" />\n    <uses-permission android:name="android.permission.WAKE_LOCK" />'),
       ("    </application>", """
        <!-- the launcher's window. singleTop: its icon brings back the game that is open over it -->
        <activity
            android:name="org.mcos.kit.MainActivity"
            android:exported="true"
            android:launchMode="singleTop"
            android:theme="@style/Start"
            android:windowSoftInputMode="adjustResize"
            android:configChanges="orientation|screenSize|screenLayout|smallestScreenSize|keyboard|keyboardHidden|navigation|uiMode|density|fontScale">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
        <activity android:name="org.mcos.launcher.SignInActivity" android:exported="false" android:theme="@style/Start"
            android:configChanges="orientation|screenSize|screenLayout|smallestScreenSize|keyboard|keyboardHidden|navigation|uiMode|density|fontScale" />
        <service android:name="org.mcos.kit.BusyService" android:exported="false" android:foregroundServiceType="dataSync" />
        <provider
            android:name="androidx.core.content.FileProvider"
            android:authorities="${applicationId}.files"
            android:exported="false"
            android:grantUriPermissions="true">
            <meta-data android:name="android.support.FILE_PROVIDER_PATHS" android:resource="@xml/files" />
        </provider>
    </application>"""))
print("ready:", info["name"], version, code)
