// SPDX-License-Identifier: GPL-3.0-or-later
package org.mcos.launcher

import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Process
import com.kdt.mcgui.ProgressLayout
import net.kdt.pojavlaunch.JMinecraftVersionList
import net.kdt.pojavlaunch.JavaGUILauncherActivity
import net.kdt.pojavlaunch.MainActivity
import net.kdt.pojavlaunch.NewJREUtil
import net.kdt.pojavlaunch.PojavProfile
import net.kdt.pojavlaunch.R
import net.kdt.pojavlaunch.Tools
import net.kdt.pojavlaunch.authenticator.microsoft.MicrosoftBackgroundLogin
import net.kdt.pojavlaunch.authenticator.microsoft.PresentedException
import net.kdt.pojavlaunch.extra.ExtraConstants
import net.kdt.pojavlaunch.extra.ExtraCore
import net.kdt.pojavlaunch.multirt.MultiRTUtils
import net.kdt.pojavlaunch.prefs.LauncherPreferences
import net.kdt.pojavlaunch.progresskeeper.ProgressKeeper
import net.kdt.pojavlaunch.progresskeeper.ProgressListener
import net.kdt.pojavlaunch.tasks.AsyncAssetManager
import net.kdt.pojavlaunch.tasks.AsyncMinecraftDownloader
import net.kdt.pojavlaunch.tasks.AsyncVersionList
import net.kdt.pojavlaunch.tasks.MinecraftDownloader
import net.kdt.pojavlaunch.value.MinecraftAccount
import net.kdt.pojavlaunch.value.launcherprofiles.LauncherProfiles
import net.kdt.pojavlaunch.value.launcherprofiles.MinecraftProfile
import org.json.JSONArray
import org.json.JSONObject
import org.mcos.kit.App
import java.io.File
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ExecutionException

/** What phone_app.py asks Amethyst for: accounts, Minecraft's files, and starting the game. */
object Game {
    private const val PROFILE = "6d636f73-0000-4000-8000-000000000001"
    private val app get() = App.app
    private var lastText = ""
    private var lastTold = 0L

    /** Puts Amethyst's own files in place (only what's new in this version) and tells the screens about its downloads. */
    private val ready by lazy {
        listOf(ProgressLayout.DOWNLOAD_MINECRAFT, ProgressLayout.UNPACK_RUNTIME, ProgressLayout.INSTALL_MODPACK,
            ProgressLayout.EXTRACT_COMPONENTS, ProgressLayout.DOWNLOAD_VERSION_LIST).forEach { name ->
            ProgressKeeper.addListener(name, object : ProgressListener {
                override fun onProgressStarted() {}
                override fun onProgressEnded() {}
                override fun onProgressUpdated(progress: Int, resid: Int, vararg va: Any?) {
                    val text = when (name) {
                        ProgressLayout.UNPACK_RUNTIME -> "Getting Java"
                        ProgressLayout.DOWNLOAD_MINECRAFT -> "Downloading Minecraft"
                        else -> "Getting ready"
                    }
                    // (it says so for every small file; Android drops an app's notifications when there are too many)
                    val now = android.os.SystemClock.elapsedRealtime()
                    if (text == lastText && now - lastTold < 500) return
                    lastText = text; lastTold = now
                    App.Bridge.emit("work", JSONObject().put("text", text).put("part", if (progress in 1..100) progress / 100.0 else JSONObject.NULL).toString())
                    App.Bridge.busy(text, progress.coerceIn(0, 100))
                }
            })
        }
        AsyncAssetManager.unpackComponents(app)
        AsyncAssetManager.unpackSingleFiles(app)
        true
    }

    // ---------------------------------------------------------------- accounts

    fun accounts(): String {
        val now = PojavProfile.getCurrentProfileName(app)
        val all = PojavProfile.getAllProfiles()
        return JSONArray(all.map { JSONObject().put("name", it.username).put("uuid", it.profileId).put("current", it.username == now || all.size == 1) }).toString()
    }

    fun signIn() = app.ui.post { app.window?.let { it.startActivity(Intent(it, SignInActivity::class.java)) } }.let { }

    fun signOut(name: String) {
        File(Tools.DIR_ACCOUNT_NEW, "$name.json").delete()
        if (PojavProfile.getCurrentProfileName(app) == name) PojavProfile.setCurrentProfile(app, PojavProfile.getAllProfilesList().firstOrNull())
    }

    fun choose(name: String) = PojavProfile.setCurrentProfile(app, name)

    /** The sign-in page gave a code: the account, or why not, goes to the screens. */
    fun signedIn(code: String) {
        MicrosoftBackgroundLogin(false, code).performLogin(null, { account ->
            if (account.isDemo) {
                File(Tools.DIR_ACCOUNT_NEW, "${account.username}.json").delete()
                told("problem", "This Microsoft account doesn't own Minecraft: Java Edition. The game for phones and consoles is a different one.")
            } else {
                PojavProfile.setCurrentProfile(app, account.username)
                told("name", account.username)
            }
        }, { told("problem", said(it)) })
    }

    fun told(what: String, text: String) = App.Bridge.emit("account", JSONObject().put(what, text).toString())

    private fun said(e: Throwable): String = when {
        e is PresentedException -> e.toString(app)
        !Tools.isOnline(app) -> "The phone isn't connected to the internet."
        else -> "Microsoft didn't let you in. Try again in a minute."
    }

    /** Signs the chosen account in again when its time is up; what went wrong, or null. */
    fun fresh(): String? {
        if (PojavProfile.getCurrentProfileContent(app, null) == null) PojavProfile.setCurrentProfile(app, PojavProfile.getAllProfilesList().firstOrNull())
        val who = PojavProfile.getCurrentProfileContent(app, null) ?: return "Sign in with your Microsoft account first."
        if (!who.isMicrosoft || System.currentTimeMillis() < who.expiresAt || !Tools.isOnline(app)) return null
        val done = CompletableFuture<String?>()
        MicrosoftBackgroundLogin(true, who.msaRefreshToken).performLogin(null, { _: MinecraftAccount -> done.complete(null) }, { done.complete(said(it) + " If it keeps happening, sign out and in again.") })
        return done.get()
    }

    // ---------------------------------------------------------------- playing

    fun running() = app.getSystemService(ActivityManager::class.java).runningAppProcesses.orEmpty().any { it.processName.endsWith(":game") }

    fun show() = app.ui.post { app.window?.let { it.startActivity(Intent(it, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)) } }.let { }

    /** How the last game ended, as far as Android knows: "memory", "crash" or "". */
    fun ended(since: Long): String {
        if (Build.VERSION.SDK_INT < 30) return ""
        val last = app.getSystemService(ActivityManager::class.java).getHistoricalProcessExitReasons(null, 0, 20)
            .firstOrNull { it.processName.endsWith(":game") && it.timestamp >= since } ?: return ""
        return when (last.reason) {
            ApplicationExitInfo.REASON_LOW_MEMORY -> "memory"
            ApplicationExitInfo.REASON_CRASH, ApplicationExitInfo.REASON_CRASH_NATIVE -> "crash"
            else -> ""
        }
    }

    fun memory(): String = JSONObject().put("whole", Tools.getTotalDeviceMemory(app)).put("auto", automatic()).toString()
    private fun automatic(): Int { LauncherPreferences.DEFAULT_PREF.edit().remove("allocation").commit(); LauncherPreferences.loadPreferences(app); return LauncherPreferences.PREF_RAM_ALLOCATION }

    /** Downloads what's missing and opens the game. Comes back once it's open. */
    fun play(json: String) {
        ready
        val a = JSONObject(json)
        val window = app.window ?: error("The launcher was closed.")
        val prefs = LauncherPreferences.DEFAULT_PREF.edit().remove("allocation").putString(LauncherPreferences.PREF_KEY_CURRENT_PROFILE, PROFILE)
        if (a.getInt("memory") > 0) prefs.putInt("allocation", a.getInt("memory"))
        prefs.commit()
        LauncherPreferences.loadPreferences(app)
        LauncherProfiles.load()
        LauncherProfiles.mainProfileJson.profiles[PROFILE] = MinecraftProfile().apply {
            name = a.getString("name")
            lastVersionId = a.getString("version")
            gameDir = a.getString("folder")
            useANGLE = a.getBoolean("vulkan")
            controlFile = a.getString("controls").ifEmpty { null }
            // (Amethyst gets newer Javas by itself; Minecraft 1.16 and older run on nothing but Java 8)
            if (a.getInt("java") == 8) javaDir = Tools.LAUNCHERPROFILES_RTPREFIX + java(8)
        }
        LauncherProfiles.write()

        val done = CompletableFuture<Unit>()
        val list = CompletableFuture<JMinecraftVersionList?>()
        AsyncVersionList().getVersionList({ list.complete(it) }, false)
        list.get()?.let { ExtraCore.setValue(ExtraConstants.RELEASE_TABLE, it) }
        val id = AsyncMinecraftDownloader.normalizeVersionId(a.getString("version"))
        MinecraftDownloader().start(window, AsyncMinecraftDownloader.getListedVersion(id), id, object : AsyncMinecraftDownloader.DoneListener {
            override fun onDownloadDone() = ProgressKeeper.waitUntilDone { done.complete(Unit) }
            override fun onDownloadFailed(e: Throwable) { done.completeExceptionally(e) }
        })
        try { done.get() } catch (e: ExecutionException) { throw e.cause ?: e }
        open(Intent(window, MainActivity::class.java).putExtra(MainActivity.INTENT_MINECRAFT_VERSION, id))
    }

    private fun java(version: Int): String {
        MultiRTUtils.getExactJreName(version)?.let { return it }
        NewJREUtil.ExternalRuntime.values().first { it.majorVersion == version }.downloadRuntime(app)
        return MultiRTUtils.getExactJreName(version) ?: error("Java $version wasn't put in completely.")
    }

    /** Forge's and NeoForge's own installers, in their own window; the launcher shows again when they're done. */
    fun installer(jar: String, args: String, java: Int) {
        ready
        java(java)
        LauncherProfiles.load()
        LauncherProfiles.write()
        val ready = CompletableFuture<Unit>()
        ProgressKeeper.waitUntilDone { ready.complete(Unit) }
        ready.get()
        val window = app.window ?: error("The launcher was closed.")
        app.ui.post {
            window.startActivity(Intent(window, JavaGUILauncherActivity::class.java)
                .putExtra("javaArgs", args.replace("{jar}", jar).replace("{agent}", "${Tools.DIR_DATA}/forge_installer/forge_installer.jar")).putExtra("openLogOutput", true))
        }
    }

    /** The game needs the memory: the launcher's process goes, Android brings its window back after the game. */
    private fun open(game: Intent) = app.ui.post {
        App.Bridge.busy(null, 0)
        app.window?.startActivity(game)
        app.ui.postDelayed({ if (app.window?.showing != true) Process.killProcess(Process.myPid()) }, 8000)
    }.let { }

    /** The game (or an installer) stopped with an error. Called in its process, just before that ends. */
    @JvmStatic fun stopped(context: Context, code: Int, signal: Boolean) {
        File(Tools.DIR_GAME_HOME, "mcos-exit.json").writeText(JSONObject().put("code", code).put("signal", signal).toString())
    }
}
