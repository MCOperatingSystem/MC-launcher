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

import java.awt.BorderLayout;
import java.awt.Dialog.ModalityType;
import java.awt.Dimension;
import java.awt.FlowLayout;
import java.awt.Font;
import java.awt.event.KeyEvent;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import javax.swing.BorderFactory;
import javax.swing.Box;
import javax.swing.BoxLayout;
import javax.swing.JButton;
import javax.swing.JComponent;
import javax.swing.JDialog;
import javax.swing.JLabel;
import javax.swing.JPanel;
import javax.swing.JProgressBar;
import javax.swing.JScrollPane;
import javax.swing.KeyStroke;
import javax.swing.SwingUtilities;
import javax.swing.WindowConstants;

import org.mini2Dx.gettext.GetText;

import com.atlauncher.App;
import com.atlauncher.data.Instance;
import com.atlauncher.gui.dialogs.ProgressDialog;
import com.atlauncher.managers.LogManager;
import com.atlauncher.utils.OS;

/**
 * MC OS crash helper: the window that opens when the game crashed or didn't start. It says in plain words what
 * broke, fixes what it safely can by itself (missing mods, wrong mod versions, mod loader, Java, memory), offers the
 * rest as buttons (turn a mod off, reset a settings file), and starts the game again.
 */
public final class CrashHelper {
    private static final int TEXT_WIDTH = 480;

    private final Instance instance;
    private final CrashLogs logs;
    private JDialog dialog;
    private JPanel problemsPanel;
    private JLabel status;
    private JProgressBar busy;
    private JButton playAgain;

    private CrashHelper(Instance instance, CrashLogs logs) {
        this.instance = instance;
        this.logs = logs;
    }

    /**
     * Opens the crash helper (from any thread) and starts fixing.
     */
    public static void show(Instance instance, CrashLogs logs) {
        CrashHelper helper = new CrashHelper(instance, logs);
        SwingUtilities.invokeLater(() -> {
            helper.build();
            Thread worker = new Thread(helper::work, "mcos-crash-helper");
            worker.setDaemon(true);
            worker.start();
        });
    }

    private void build() {
        String title = logs.didNotStart ? GetText.tr("{0} Didn't Start", instance.launcher.name)
                : GetText.tr("{0} Crashed", instance.launcher.name);
        dialog = new JDialog(App.launcher.getParent(), title, ModalityType.MODELESS);
        dialog.setDefaultCloseOperation(WindowConstants.DISPOSE_ON_CLOSE);

        JPanel content = new JPanel(new BorderLayout(0, 12));
        content.setBorder(BorderFactory.createEmptyBorder(16, 20, 16, 20));

        JLabel heading = new JLabel(logs.didNotStart ? GetText.tr("Minecraft didn't start.")
                : GetText.tr("Minecraft crashed."));
        heading.setFont(heading.getFont().deriveFont(Font.BOLD, heading.getFont().getSize2D() * 1.4f));
        JPanel top = new JPanel(new BorderLayout(0, 6));
        top.add(heading, BorderLayout.NORTH);
        status = new JLabel(GetText.tr("Looking at what went wrong..."));
        top.add(status, BorderLayout.CENTER);
        busy = new JProgressBar();
        busy.setIndeterminate(true);
        top.add(busy, BorderLayout.SOUTH);
        content.add(top, BorderLayout.NORTH);

        problemsPanel = new JPanel();
        problemsPanel.setLayout(new BoxLayout(problemsPanel, BoxLayout.Y_AXIS));
        JScrollPane scroll = new JScrollPane(problemsPanel);
        scroll.setBorder(BorderFactory.createEmptyBorder());
        scroll.getVerticalScrollBar().setUnitIncrement(16);
        scroll.setPreferredSize(new Dimension(TEXT_WIDTH + 40, 260));
        content.add(scroll, BorderLayout.CENTER);

        JPanel buttons = new JPanel(new FlowLayout(FlowLayout.RIGHT, 8, 0));
        Path report = logs.mainFile();
        if (report != null) {
            JButton open = new JButton(GetText.tr("Open Crash Report"));
            open.addActionListener(e -> OS.openFile(report));
            buttons.add(open);
        }
        JButton close = new JButton(GetText.tr("Close"));
        close.addActionListener(e -> dialog.dispose());
        buttons.add(close);
        playAgain = new JButton(GetText.tr("Play Again"));
        playAgain.setEnabled(false);
        playAgain.addActionListener(e -> {
            dialog.dispose();
            if (!App.launcher.minecraftLaunched && instance.launch()) {
                App.launcher.setMinecraftLaunched(true);
            }
        });
        buttons.add(playAgain);
        content.add(buttons, BorderLayout.SOUTH);

        dialog.getRootPane().registerKeyboardAction(e -> dialog.dispose(),
                KeyStroke.getKeyStroke(KeyEvent.VK_ESCAPE, 0), JComponent.WHEN_IN_FOCUSED_WINDOW);
        dialog.getRootPane().setDefaultButton(playAgain);
        dialog.setContentPane(content);
        dialog.pack();
        dialog.setLocationRelativeTo(App.launcher.getParent());
        dialog.setVisible(true);
    }

    /** One problem in the window. */
    private final class Row {
        final JPanel panel = new JPanel();
        final JLabel result = new JLabel();
        final JPanel actions = new JPanel(new FlowLayout(FlowLayout.LEFT, 0, 0));

        Row(Problem problem) {
            panel.setLayout(new BoxLayout(panel, BoxLayout.Y_AXIS));
            panel.setBorder(BorderFactory.createEmptyBorder(0, 0, 14, 0));
            JLabel title = new JLabel(html(problem.title()));
            title.setFont(title.getFont().deriveFont(Font.BOLD));
            panel.add(left(title));
            panel.add(left(new JLabel(html(problem.explanation()))));
            panel.add(left(result));
            panel.add(Box.createVerticalStrut(4));
            panel.add(left(actions));
        }

        void result(String text) {
            result.setText(text == null ? "" : html(text));
        }
    }

    private void work() {
        ProgressDialog<Void> downloads = new ProgressDialog<>(GetText.tr("Downloading"), true, dialog);
        try {
            CrashFixer fixer = new CrashFixer(instance, downloads);
            List<Problem> problems = CrashDiagnosis.diagnose(logs, fixer.mods());
            LogManager.info("Crash helper found: " + problems);

            List<Row> rows = new ArrayList<>();
            onUi(() -> {
                for (Problem problem : problems) {
                    Row row = new Row(problem);
                    rows.add(row);
                    problemsPanel.add(row.panel);
                }
                status.setText(GetText.tr("Fixing what can be fixed..."));
                dialog.pack();
            });

            int fixed = 0;
            int offered = 0;
            for (int i = 0; i < problems.size(); i++) {
                Problem problem = problems.get(i);
                Row row = rows.get(i);
                onUi(() -> row.result(GetText.tr("Fixing...")));
                String done = fixer.fix(problem);
                List<CrashFixer.Offer> offers = fixer.offers(problem, done != null);
                if (done != null) {
                    fixed++;
                    LogManager.info("Crash helper: " + done);
                }
                offered += offers.size();
                onUi(() -> {
                    row.result(done != null ? "✔ " + done
                            : offers.isEmpty() ? "" : GetText.tr("This can't be fixed by itself. You choose:"));
                    List<JButton> buttons = new ArrayList<>();
                    for (CrashFixer.Offer offer : offers) {
                        JButton button = new JButton(offer.label);
                        buttons.add(button);
                        button.addActionListener(e -> accept(fixer, offer, row, buttons));
                        row.actions.add(button);
                        row.actions.add(Box.createHorizontalStrut(8));
                    }
                    dialog.pack();
                });
            }

            String summary;
            if (fixed > 0) {
                summary = GetText.tr("Fixed. Press Play Again to start the game.");
            } else if (offered > 0) {
                summary = GetText.tr("Choose what to do below, then press Play Again.");
            } else {
                summary = GetText.tr("This couldn't be fixed automatically. You can still try again.");
            }
            onUi(() -> finish(summary));
        } catch (RuntimeException e) {
            LogManager.logStackTrace("Crash helper failed", e);
            onUi(() -> finish(GetText.tr("Something went wrong while looking at the crash.")));
        } finally {
            SwingUtilities.invokeLater(downloads::dispose);
        }
    }

    private void accept(CrashFixer fixer, CrashFixer.Offer offer, Row row, List<JButton> buttons) {
        buttons.forEach(b -> b.setEnabled(false));
        playAgain.setEnabled(false);
        busy.setVisible(true);
        Thread thread = new Thread(() -> {
            String text;
            try {
                text = "✔ " + fixer.accept(offer);
                LogManager.info("Crash helper: " + text);
            } catch (Exception e) {
                LogManager.logStackTrace("Crash helper couldn't " + offer.label, e);
                text = GetText.tr("That didn't work: {0}", e.getMessage());
                SwingUtilities.invokeLater(() -> buttons.forEach(b -> b.setEnabled(true)));
            }
            String shown = text;
            onUi(() -> {
                row.result(shown);
                finish(GetText.tr("Press Play Again to start the game."));
            });
        }, "mcos-crash-helper-offer");
        thread.setDaemon(true);
        thread.start();
    }

    private void finish(String text) {
        status.setText(text);
        busy.setVisible(false);
        playAgain.setEnabled(true);
        playAgain.requestFocusInWindow();
        dialog.pack();
    }

    private static JComponent left(JComponent component) {
        component.setAlignmentX(JComponent.LEFT_ALIGNMENT);
        return component;
    }

    private static String html(String text) {
        return "<html><div style='width:" + TEXT_WIDTH + "px'>" + text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace("\n", "<br>") + "</div></html>";
    }

    private static void onUi(Runnable runnable) {
        try {
            SwingUtilities.invokeAndWait(runnable);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (java.lang.reflect.InvocationTargetException e) {
            LogManager.logStackTrace("Crash helper window", e);
        }
    }
}
