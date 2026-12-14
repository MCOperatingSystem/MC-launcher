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
package com.atlauncher.gui.tabs;

import java.awt.Component;
import java.awt.Cursor;
import java.awt.FlowLayout;
import java.awt.event.ComponentAdapter;
import java.awt.event.ComponentEvent;
import java.awt.event.MouseAdapter;
import java.awt.event.MouseEvent;
import java.io.File;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;

import javax.swing.BorderFactory;
import javax.swing.Box;
import javax.swing.BoxLayout;
import javax.swing.JButton;
import javax.swing.JComboBox;
import javax.swing.JLabel;
import javax.swing.JPanel;
import javax.swing.SwingUtilities;

import org.mini2Dx.gettext.GetText;

import com.atlauncher.App;
import com.atlauncher.FileSystem;
import com.atlauncher.constants.UIConstants;
import com.atlauncher.data.MicrosoftAccount;
import com.atlauncher.data.microsoft.Cape;
import com.atlauncher.data.microsoft.Profile;
import com.atlauncher.data.microsoft.Skin;
import com.atlauncher.gui.dialogs.ChangeSkinDialog;
import com.atlauncher.gui.dialogs.SkinEditorDialog;
import com.atlauncher.gui.panels.HierarchyPanel;
import com.atlauncher.managers.AccountManager;
import com.atlauncher.managers.DialogManager;
import com.atlauncher.managers.LogManager;
import com.atlauncher.network.Download;
import com.atlauncher.network.NetworkAllowlist;
import com.atlauncher.prism.PrismAccount;
import com.atlauncher.prism.PrismInstall;
import com.atlauncher.utils.ComboItem;
import com.atlauncher.utils.MicrosoftAuthAPI;
import com.atlauncher.utils.MojangAPIUtils;
import com.atlauncher.utils.SkinUtils;

/**
 * MC OS: one place to change your skin and cape. It works with the Microsoft account you signed in with (through
 * Prism Launcher, which starts the game), or with the offline account picked in the Accounts tab.
 */
public class SkinTab extends HierarchyPanel implements Tab {
    private MicrosoftAccount account;
    private JLabel who;
    private JLabel preview;
    private JPanel buttons;
    private JPanel capeRow;
    private JComboBox<ComboItem<String>> capes;
    private JButton signIn;
    private boolean updatingCapes;

    public SkinTab() {
        super();
        setLayout(new BoxLayout(this, BoxLayout.Y_AXIS));
        setBorder(BorderFactory.createEmptyBorder(24, 24, 24, 24));
    }

    @Override
    public String getTitle() {
        return GetText.tr("Skin");
    }

    @Override
    public String getAnalyticsScreenViewName() {
        return "Skin";
    }

    @Override
    protected void createViewModel() {
    }

    @Override
    protected void onShow() {
        JLabel title = new JLabel(GetText.tr("Your Skin"));
        title.setFont(App.THEME.getNormalFont().deriveFont(26.0F));
        title.setAlignmentX(Component.CENTER_ALIGNMENT);

        who = new JLabel(" ");
        who.setAlignmentX(Component.CENTER_ALIGNMENT);

        preview = new JLabel(SkinUtils.getDefaultSkin());
        preview.setAlignmentX(Component.CENTER_ALIGNMENT);
        preview.setCursor(Cursor.getPredefinedCursor(Cursor.HAND_CURSOR));
        preview.addMouseListener(new MouseAdapter() {
            @Override
            public void mouseClicked(MouseEvent e) {
                changeSkin();
            }
        });

        buttons = new JPanel(new FlowLayout(FlowLayout.CENTER, 8, 0));
        buttons.setAlignmentX(Component.CENTER_ALIGNMENT);
        JButton change = new JButton(GetText.tr("Change Skin"));
        change.setFont(App.THEME.getNormalFont().deriveFont(17.0F));
        change.setToolTipText(GetText.tr("Pick a skin .png file from your computer"));
        change.addActionListener(e -> changeSkin());
        buttons.add(change);
        JButton paint = new JButton(GetText.tr("Paint Your Own Skin"));
        paint.setToolTipText(GetText.tr("Draw a skin yourself in the built in 3D skin editor"));
        paint.addActionListener(e -> {
            if (account != null) {
                new SkinEditorDialog(account).setVisible(true);
                loadInBackground();
            }
        });
        buttons.add(paint);

        capeRow = new JPanel(new FlowLayout(FlowLayout.CENTER, 8, 0));
        capeRow.setAlignmentX(Component.CENTER_ALIGNMENT);
        capeRow.add(new JLabel(GetText.tr("Cape") + ":"));
        capes = new JComboBox<>();
        capes.addActionListener(e -> {
            if (!updatingCapes) {
                changeCape();
            }
        });
        capeRow.add(capes);
        capeRow.setVisible(false);

        signIn = new JButton(GetText.tr("Sign In With Microsoft"));
        signIn.setFont(App.THEME.getNormalFont().deriveFont(17.0F));
        signIn.setAlignmentX(Component.CENTER_ALIGNMENT);
        signIn.addActionListener(e -> signIn());

        add(Box.createVerticalGlue());
        add(title);
        add(Box.createVerticalStrut(6));
        add(who);
        add(Box.createVerticalStrut(18));
        add(preview);
        add(Box.createVerticalStrut(18));
        add(buttons);
        add(Box.createVerticalStrut(12));
        add(capeRow);
        add(signIn);
        add(Box.createVerticalGlue());

        addComponentListener(new ComponentAdapter() {
            @Override
            public void componentShown(ComponentEvent e) {
                refresh();
            }
        });
        refresh();
    }

    /** Picks the account again (someone may have signed in since) and shows it. */
    private void refresh() {
        PrismAccount prism = PrismAccount.find();
        if (prism != null) {
            if (account == null || account.prismAccount == null || !prism.uuid.equals(account.uuid)) {
                account = MicrosoftAccount.fromPrism(prism);
            }
        } else {
            account = AccountManager.getSelectedAccount();
        }

        boolean has = account != null;
        buttons.setVisible(has);
        signIn.setVisible(!has);
        capeRow.setVisible(false);
        if (!has) {
            who.setText(GetText.tr("Sign in with your Microsoft account to change your skin."));
            preview.setIcon(SkinUtils.getDefaultSkin());
            return;
        }
        who.setText(account.offline
                ? GetText.tr("Offline account {0} (only you see this skin)", account.minecraftUsername)
                : GetText.tr("Signed in as {0}", account.minecraftUsername));
        showSkinFile();
        if (!account.offline) {
            loadInBackground();
        }
    }

    private void showSkinFile() {
        preview.setIcon(account == null ? SkinUtils.getDefaultSkin() : account.getMinecraftSkin());
    }

    /** Downloads the current skin and the list of capes, without blocking the window. */
    private void loadInBackground() {
        final MicrosoftAccount current = account;
        if (current == null || current.offline) {
            showSkinFile();
            return;
        }
        new Thread(() -> {
            Profile profile = null;
            try {
                if (current.refreshAccessToken()) {
                    profile = MicrosoftAuthAPI.getMcProfile(current.getAccessToken());
                }
            } catch (Exception e) {
                LogManager.logStackTrace("Couldn't get the Minecraft profile", e);
            }
            if (profile != null) {
                downloadSkin(current, profile);
            }
            final Profile loaded = profile;
            SwingUtilities.invokeLater(() -> {
                if (current != account) {
                    return;
                }
                showSkinFile();
                showCapes(loaded);
            });
        }, "SkinTab").start();
    }

    private static void downloadSkin(MicrosoftAccount account, Profile profile) {
        String url = null;
        for (Skin skin : profile.skins == null ? new ArrayList<Skin>() : profile.skins) {
            if ("ACTIVE".equalsIgnoreCase(skin.state)) {
                url = skin.url;
            }
        }
        if (url == null || !NetworkAllowlist.isAllowedUrl(url)) {
            return;
        }
        File file = FileSystem.SKINS.resolve(account.getUUIDNoDashes() + ".png").toFile();
        try {
            Files.createDirectories(file.toPath().getParent());
            File temp = new File(file.getPath() + ".download");
            Download.build().setUrl(url).downloadTo(temp.toPath()).downloadFile();
            Files.move(temp.toPath(), file.toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING);
        } catch (Exception e) {
            LogManager.logStackTrace("Couldn't download the skin", e);
        }
    }

    private void showCapes(Profile profile) {
        List<Cape> owned = profile == null || profile.capes == null ? new ArrayList<>() : profile.capes;
        if (owned.isEmpty()) {
            capeRow.setVisible(false);
            return;
        }
        updatingCapes = true;
        capes.removeAllItems();
        capes.addItem(new ComboItem<>(null, GetText.tr("No Cape")));
        for (Cape cape : owned) {
            ComboItem<String> item = new ComboItem<>(cape.id, cape.alias == null ? cape.id : cape.alias);
            capes.addItem(item);
            if ("ACTIVE".equalsIgnoreCase(cape.state)) {
                capes.setSelectedItem(item);
            }
        }
        updatingCapes = false;
        capeRow.setVisible(true);
        revalidate();
    }

    @SuppressWarnings("unchecked")
    private void changeCape() {
        final MicrosoftAccount current = account;
        ComboItem<String> item = (ComboItem<String>) capes.getSelectedItem();
        if (current == null || item == null) {
            return;
        }
        final String capeId = item.getValue();
        capes.setEnabled(false);
        new Thread(() -> {
            boolean ok = current.refreshAccessToken() && MojangAPIUtils.setCape(current, capeId);
            SwingUtilities.invokeLater(() -> {
                capes.setEnabled(true);
                if (!ok) {
                    DialogManager.okDialog().setTitle(GetText.tr("Couldn't Change Cape"))
                            .setContent(GetText.tr("Your cape couldn't be changed. Check your internet and try again."))
                            .setType(DialogManager.ERROR).show();
                    loadInBackground();
                }
            });
        }, "SkinTab cape").start();
    }

    private void changeSkin() {
        if (account == null) {
            return;
        }
        new ChangeSkinDialog(account).setVisible(true);
        showSkinFile();
        loadInBackground();
    }

    private void signIn() {
        PrismInstall prism = PrismInstall.find();
        if (prism == null) {
            App.navigate(UIConstants.LAUNCHER_ACCOUNTS_TAB);
            return;
        }
        try {
            new ProcessBuilder(prism.command).start();
            DialogManager.okDialog().setTitle(GetText.tr("Sign In"))
                    .setContent(GetText.tr("Sign in to your Microsoft account in the window that just opened. "
                            + "When you're done, close that window and come back here."))
                    .setType(DialogManager.INFO).show();
        } catch (Exception e) {
            LogManager.logStackTrace("Couldn't open Prism Launcher to sign in", e);
        }
        refresh();
    }

    @Override
    protected void onDestroy() {
        account = null;
        who = null;
        preview = null;
        buttons = null;
        capeRow = null;
        capes = null;
        signIn = null;
    }
}
