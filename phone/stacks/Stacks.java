// SPDX-License-Identifier: GPL-3.0-or-later
import java.io.File;
import java.io.PrintWriter;
import java.util.Map;

/** For the phone test only: writes what the game's threads are doing to a file, every 5 seconds. -javaagent:stacks.jar=FILE
    It starts late and does without lambdas: Amethyst's own agent changes classes at the start, and breaks when others load too. */
public class Stacks extends Thread {
    private final String file;

    private Stacks(String file) {
        super("stacks");
        this.file = file;
        setDaemon(true);
    }

    public static void premain(String file) { new Stacks(file).start(); }

    @Override public void run() {
        try {
            for (Thread.sleep(45000); ; Thread.sleep(5000)) {
                File fresh = new File(file.concat(".new"));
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
                fresh.renameTo(new File(file));
            }
        } catch (Exception e) {
            e.printStackTrace();
        }
    }
}
