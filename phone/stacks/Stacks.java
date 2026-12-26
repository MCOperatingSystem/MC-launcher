// SPDX-License-Identifier: GPL-3.0-or-later
import java.io.PrintWriter;
import java.util.Map;

/** For the phone test only: writes what the game's threads are doing to a file, every 5 seconds. -javaagent:stacks.jar=FILE */
public class Stacks {
    public static void premain(String file) {
        Thread t = new Thread(() -> {
            while (true) {
                try (PrintWriter out = new PrintWriter(file + ".new")) {
                    for (Map.Entry<Thread, StackTraceElement[]> e : Thread.getAllStackTraces().entrySet()) {
                        out.println("\"" + e.getKey().getName() + "\" " + e.getKey().getState());
                        for (StackTraceElement s : e.getValue()) out.println("    at " + s);
                        out.println();
                    }
                } catch (Exception e) { e.printStackTrace(); }
                new java.io.File(file + ".new").renameTo(new java.io.File(file));
                try { Thread.sleep(5000); } catch (InterruptedException e) { return; }
            }
        }, "stacks");
        t.setDaemon(true);
        t.start();
    }
}
