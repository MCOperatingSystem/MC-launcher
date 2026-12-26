// SPDX-License-Identifier: GPL-3.0-or-later
package net.kdt.pojavlaunch;

import android.content.Context;

import androidx.annotation.Keep;

/** Amethyst calls this when the game stops with an error. The launcher's own screen explains it (phone_app.py). */
@Keep
public class ExitActivity extends android.app.Activity {
    public static void showExitMessage(Context context, int code, boolean isSignal) {
        org.mcos.launcher.Game.stopped(context, code, isSignal);
    }
}
