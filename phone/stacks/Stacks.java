// SPDX-License-Identifier: GPL-3.0-or-later
import java.io.File;
import java.io.PrintWriter;
import java.util.Map;

/** For the phone test only: writes what the game's threads are doing to a file, every 5 seconds.
    It's a mod, not a Java agent: Amethyst has an agent of its own, and the game doesn't start with two. */
public class Stacks extends Thread {
    private static final String FILE = "/data/data/org.mcos.launcher/files/minecraft/stacks.txt";

    public static void begin() {
        Stacks s = new Stacks();
        s.setName("stacks");
        s.setDaemon(true);
        s.start();
    }

    @Override public void run() {
        try {
            for (; ; Thread.sleep(5000)) {
                File fresh = new File(FILE + ".new");
                PrintWriter out = new PrintWriter(fresh);
                for (Map.Entry<Thread, StackTraceElement[]> e : Thread.getAllStackTraces().entrySet()) {
                    out.print('"');
                    out.print(e.getKey().getName());
                    out.print("\" ");
                    out.println(e.getKey().getState());
                    for (StackTraceElement s : e.getValue()) {
                        out.print("    at ");
                        out.println(s);
                    }
                    out.println();
                }
                out.close();
                fresh.renameTo(new File(FILE));
            }
        } catch (Exception e) {
            e.printStackTrace();
        }
    }
}
