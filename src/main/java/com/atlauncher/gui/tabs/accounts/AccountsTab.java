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
package com.atlauncher.gui.tabs.accounts;

import java.awt.BorderLayout;
import java.awt.Component;
import java.awt.Cursor;
import java.awt.FlowLayout;
import java.awt.GridBagConstraints;
import java.awt.GridBagLayout;
import java.awt.Insets;
import java.awt.event.ItemEvent;
import java.awt.event.MouseAdapter;
import java.awt.event.MouseEvent;

import javax.swing.BorderFactory;
import javax.swing.Box;
import javax.swing.BoxLayout;
import javax.swing.JButton;
import javax.swing.JComboBox;
import javax.swing.JEditorPane;
import javax.swing.JLabel;
import javax.swing.JMenuItem;
import javax.swing.JPanel;
import javax.swing.JPopupMenu;
import javax.swing.event.HyperlinkEvent;

import org.mini2Dx.gettext.GetText;

import com.atlauncher.App;
import com.atlauncher.builders.HTMLBuilder;
import com.atlauncher.constants.Constants;
import com.atlauncher.data.MicrosoftAccount;
import com.atlauncher.gui.dialogs.LoginWithMicrosoftDialog;
import com.atlauncher.gui.dialogs.ProgressDialog;
import com.atlauncher.gui.panels.HierarchyPanel;
import com.atlauncher.gui.tabs.Tab;
import com.atlauncher.managers.AccountManager;
import com.atlauncher.managers.DialogManager;
import com.atlauncher.utils.ComboItem;
import com.atlauncher.utils.OS;
import com.atlauncher.utils.SkinUtils;
import com.atlauncher.utils.Utils;
import com.atlauncher.viewmodel.base.IAccountsViewModel;
import com.atlauncher.viewmodel.impl.AccountsViewModel;

public class AccountsTab extends HierarchyPanel implements Tab {
    private static final long serialVersionUID = 2493791137600123223L;

    private IAccountsViewModel viewModel;

    private JLabel userSkin;
    private JPanel skinButtons;
    private JButton reloadSkinButton;
    private JButton goToSkinTab;
    private JComboBox<ComboItem<String>> accountsComboBox;
    private JButton deleteButton;
    private JButton loginWithMicrosoftButton;
    private JButton addOfflineAccountButton;
    private JMenuItem updateUsername;
    private JMenuItem refreshAccessTokenMenuItem;
    private JMenuItem updateSkin;
    private JMenuItem changeSkin;
    private JPopupMenu contextMenu; // Right click menu

    public AccountsTab() {
        super(new BorderLayout());
    }

    @Override
    protected void onShow() {
        JPanel infoPanel = new JPanel();
        infoPanel.setLayout(new BorderLayout());
        infoPanel.setBorder(BorderFactory.createEmptyBorder(60, 250, 0, 250));

        JEditorPane infoTextPane = new JEditorPane("text/html", new HTMLBuilder().center().text(GetText.tr(
                "Add an offline account with any player name to play. Offline accounts can play singleplayer, LAN and "
                    + "servers running in offline mode, and you'll see your own skin in game.<br><br>Signing in "
                    + "with Microsoft lets you play on online servers and lets everyone see your skin."))
            .build());
        infoTextPane.setEditable(false);
        infoTextPane.setFocusable(false);
        infoTextPane.addHyperlinkListener(e -> {
            if (e.getEventType() == HyperlinkEvent.EventType.ACTIVATED) {
                OS.openWebBrowser(e.getURL());
            }
        });

        infoPanel.add(infoTextPane);

        JPanel rightPanel = new JPanel();
        rightPanel.setLayout(new BorderLayout());

        JPanel bottomPanel = new JPanel();
        bottomPanel.setLayout(new GridBagLayout());
        GridBagConstraints gbc = new GridBagConstraints();

        gbc.gridx = 0;
        gbc.gridy = 0;
        gbc.gridwidth = 2;
        Insets TOP_INSETS = new Insets(0, 0, 20, 0);
        gbc.insets = TOP_INSETS;
        gbc.anchor = GridBagConstraints.CENTER;

        accountsComboBox = new JComboBox<>();
        accountsComboBox.setName("accountsTabAccountsComboBox");
        accountsComboBox.addItemListener(e -> {
            if (e.getStateChange() == ItemEvent.SELECTED) {
                viewModel.setSelectedAccount(accountsComboBox.getSelectedIndex());
            }
        });
        bottomPanel.add(accountsComboBox, gbc);

        gbc.gridx = 0;
        gbc.gridy++;
        gbc.gridwidth = 2;
        Insets BOTTOM_INSETS = new Insets(10, 0, 0, 0);
        gbc.insets = BOTTOM_INSETS;
        gbc.anchor = GridBagConstraints.CENTER;
        JPanel buttons = new JPanel();
        buttons.setLayout(new FlowLayout());
        deleteButton = new JButton(GetText.tr("Delete"));
        deleteButton.setVisible(false);
        deleteButton.addActionListener(e -> {
            int ret = DialogManager
                .yesNoDialog()
                .setTitle(GetText.tr("Delete"))
                .setContent(GetText.tr("Are you sure you want " +
                    "to delete this account?"))
                .setType(DialogManager.WARNING).show();
            if (ret == DialogManager.YES_OPTION) {
                viewModel.deleteAccount();
            }
        });
        loginWithMicrosoftButton = new JButton();
        loginWithMicrosoftButton.setBorderPainted(false);
        loginWithMicrosoftButton.setToolTipText(GetText.tr("Sign In with Microsoft"));
        loginWithMicrosoftButton.setIcon(Utils.getIconImage(
            App.THEME.getResourcePath("image/providers", "sign-in-with-microsoft")));
        loginWithMicrosoftButton.addActionListener(e -> {
            // TODO This should be handled by some reaction via listener
            int numberOfAccountsBefore = viewModel.accountCount();

            LoginWithMicrosoftDialog loginWithMicrosoftDialog = new LoginWithMicrosoftDialog();
            loginWithMicrosoftDialog.setVisible(true);

            if (numberOfAccountsBefore != viewModel.accountCount()) {
                // account was added, so get the skin
                if (loginWithMicrosoftDialog.account != null) {
                    loginWithMicrosoftDialog.account.updateSkin();
                }

                viewModel.pushNewAccounts();
                selectAccountInComboBox(AccountManager.getSelectedAccount());
            }
        });
        buttons.add(deleteButton);
        loginWithMicrosoftButton.setVisible(Constants.isMicrosoftLoginAvailable());

        addOfflineAccountButton = new JButton(GetText.tr("Add Offline Account"));
        addOfflineAccountButton.setToolTipText(GetText.tr("Play with any player name, without signing in"));
        addOfflineAccountButton.addActionListener(e -> addOfflineAccount());

        buttons.add(loginWithMicrosoftButton);
        buttons.add(addOfflineAccountButton);
        bottomPanel.add(buttons, gbc);

        rightPanel.add(bottomPanel, BorderLayout.CENTER);

        contextMenu = new JPopupMenu();

        JMenuItem editSkin = new JMenuItem(GetText.tr("Edit Skin"));
        editSkin.addActionListener(e -> editSkin());
        contextMenu.add(editSkin);

        changeSkin = new JMenuItem(GetText.tr("Upload Skin File"));
        changeSkin.addActionListener(e -> changeSkin());
        contextMenu.add(changeSkin);

        updateSkin = new JMenuItem(GetText.tr("Reload Skin"));
        updateSkin.addActionListener(e -> reloadSkin());
        contextMenu.add(updateSkin);

        updateUsername = new JMenuItem(GetText.tr("Update Username"));
        updateUsername.addActionListener(e -> viewModel.updateUsername());
        contextMenu.add(updateUsername);

        refreshAccessTokenMenuItem = new JMenuItem(GetText.tr("Refresh Access Token"));
        refreshAccessTokenMenuItem.setVisible(false);
        refreshAccessTokenMenuItem.addActionListener(e -> refreshAccessToken());
        contextMenu.add(refreshAccessTokenMenuItem);

        userSkin = new JLabel(SkinUtils.getDefaultSkin());
        userSkin.setAlignmentX(Component.CENTER_ALIGNMENT);
        userSkin.addMouseListener(new MouseAdapter() {
            @Override
            public void mousePressed(MouseEvent e) {
                if (accountsComboBox.getSelectedIndex() == 0) {
                    return;
                }

                if (e.getButton() == MouseEvent.BUTTON3) {
                    contextMenu.show(userSkin, e.getX(), e.getY());
                } else if (e.getButton() == MouseEvent.BUTTON1) {
                    editSkin();
                }
            }
        });

        skinButtons = new JPanel();
        skinButtons.setLayout(new BoxLayout(skinButtons, BoxLayout.Y_AXIS));
        skinButtons.setAlignmentX(Component.CENTER_ALIGNMENT);
        skinButtons.setVisible(false);
        addSkinButton(GetText.tr("Edit Skin"), GetText.tr("Paint your skin in the built in 3D skin editor"),
            this::editSkin);
        addSkinButton(GetText.tr("Upload Skin File"),
            GetText.tr("Use a skin .png file you already have"), this::changeSkin);
        reloadSkinButton = addSkinButton(GetText.tr("Reload Skin"), GetText.tr("Download your current skin again"),
            this::reloadSkin);

        JPanel skinPanel = new JPanel();
        skinPanel.setLayout(new BoxLayout(skinPanel, BoxLayout.Y_AXIS));
        skinPanel.setBorder(BorderFactory.createEmptyBorder(0, 60, 0, 0));
        skinPanel.add(Box.createVerticalGlue());
        skinPanel.add(userSkin);
        skinPanel.add(Box.createVerticalStrut(12));
        skinPanel.add(skinButtons);

        // MC OS: the Microsoft account is signed in through Prism, so it isn't listed here; point to the Skin tab
        goToSkinTab = new JButton(GetText.tr("Change Skin"));
        goToSkinTab.setAlignmentX(Component.CENTER_ALIGNMENT);
        goToSkinTab.setToolTipText(GetText.tr("Change the skin of the account you play with, in the Skin tab"));
        goToSkinTab.addActionListener(e -> App.navigate(com.atlauncher.constants.UIConstants.LAUNCHER_SKIN_TAB));
        skinPanel.add(goToSkinTab);
        skinPanel.add(Box.createVerticalGlue());

        add(infoPanel, BorderLayout.NORTH);
        add(skinPanel, BorderLayout.WEST);
        add(rightPanel, BorderLayout.CENTER);

        observe();

        accountsComboBox.setSelectedIndex(0);
    }

    /**
     * The combo box holds "Add An Account" followed by the accounts in order, so select by index.
     */
    private void selectAccountInComboBox(MicrosoftAccount account) {
        int index = AccountManager.getAccounts().indexOf(account);
        if (index != -1 && index + 1 < accountsComboBox.getItemCount()) {
            accountsComboBox.setSelectedIndex(index + 1);
        }
    }

    private void addOfflineAccount() {
        String name = DialogManager.okDialog().setTitle(GetText.tr("Add Offline Account"))
            .setContent(GetText.tr("Player name (3 to 16 letters, numbers or _):")).showInput("");

        if (name == null) {
            return;
        }
        name = name.trim();

        if (!name.matches("[A-Za-z0-9_]{3,16}")) {
            DialogManager.okDialog().setTitle(GetText.tr("Invalid Player Name"))
                .setContent(GetText.tr("Player names must be 3 to 16 characters long and can only use letters, "
                    + "numbers and _."))
                .setType(DialogManager.ERROR).show();
            return;
        }

        for (MicrosoftAccount existing : AccountManager.getAccounts()) {
            if (existing.offline && existing.minecraftUsername.equalsIgnoreCase(name)) {
                DialogManager.okDialog().setTitle(GetText.tr("Account Already Added"))
                    .setContent(GetText.tr("There is already an offline account called {0}.", name))
                    .setType(DialogManager.ERROR).show();
                return;
            }
        }

        MicrosoftAccount account = MicrosoftAccount.createOffline(name);
        AccountManager.addAccount(account);
        viewModel.pushNewAccounts();
        selectAccountInComboBox(AccountManager.getSelectedAccount());
    }

    private JButton addSkinButton(String text, String tooltip, Runnable action) {
        JButton button = new JButton(text);
        button.setToolTipText(tooltip);
        button.setAlignmentX(Component.CENTER_ALIGNMENT);
        button.setMaximumSize(new java.awt.Dimension(Integer.MAX_VALUE, button.getPreferredSize().height));
        button.addActionListener(e -> action.run());
        if (skinButtons.getComponentCount() != 0) {
            skinButtons.add(Box.createVerticalStrut(6));
        }
        skinButtons.add(button);
        return button;
    }

    private void editSkin() {
        viewModel.editSkin();
        refreshSkin();
    }

    private void changeSkin() {
        viewModel.changeSkin();
        refreshSkin();
    }

    private void reloadSkin() {
        viewModel.updateSkin();
        refreshSkin();
    }

    // TODO Have this done via listener
    // To describe, userSkin icon should be reactive, not active.
    private void refreshSkin() {
        MicrosoftAccount account = viewModel.getSelectedAccount();
        if (account != null) {
            userSkin.setIcon(account.getMinecraftSkin());
        }
    }

    /**
     * Refresh the access token, and react to result
     */
    private void refreshAccessToken() {
        MicrosoftAccount account = viewModel.getSelectedAccount();
        if (account == null) {
            return;
        }

        final ProgressDialog<Boolean> dialog = new ProgressDialog<>(
            GetText.tr("Refreshing Access Token For {0}", account.minecraftUsername),
            0,
            GetText.tr("Refreshing Access Token For {0}", account.minecraftUsername),
            "Aborting refreshing access token for " + account.minecraftUsername);

        dialog.addThread(new Thread(() -> {
            boolean success = viewModel.refreshAccessToken();
            dialog.setReturnValue(success);
            dialog.close();
        }));
        dialog.start();

        boolean success = Boolean.TRUE.equals(dialog.getReturnValue());

        if (success) {
            DialogManager
                .okDialog()
                .setTitle(GetText.tr("Access Token Refreshed"))
                .setContent(
                    GetText.tr("Access token refreshed successfully"))
                .setType(DialogManager.INFO)
                .show();
        } else {
            DialogManager
                .okDialog()
                .setTitle(GetText.tr("Failed To Refresh Access Token"))
                .setContent(GetText.tr("Failed to refresh accessToken. Please login again."))
                .setType(DialogManager.ERROR)
                .show();

            LoginWithMicrosoftDialog loginWithMicrosoftDialog = new LoginWithMicrosoftDialog(account);
            loginWithMicrosoftDialog.setVisible(true);
        }
    }

    /**
     * Start observing state changes from view model
     */
    private void observe() {
        viewModel.onAccountSelected(account -> {
            if (account == null) {
                deleteButton.setVisible(false);
                skinButtons.setVisible(false);
                goToSkinTab.setVisible(true);
                userSkin.setIcon(SkinUtils.getDefaultSkin());
                userSkin.setCursor(Cursor.getDefaultCursor());
                userSkin.setToolTipText(null);
                loginWithMicrosoftButton.setVisible(Constants.isMicrosoftLoginAvailable());
                addOfflineAccountButton.setVisible(true);
                refreshAccessTokenMenuItem.setVisible(false);
            } else {
                deleteButton.setVisible(true);
                loginWithMicrosoftButton.setVisible(Constants.isMicrosoftLoginAvailable());
                addOfflineAccountButton.setVisible(true);

                // offline accounts have no Microsoft login, so can't upload or download skins
                refreshAccessTokenMenuItem.setVisible(!account.offline);
                updateUsername.setVisible(!account.offline);
                updateSkin.setVisible(!account.offline);
                reloadSkinButton.setVisible(!account.offline);

                deleteButton.setText(GetText.tr("Delete"));
                skinButtons.setVisible(true);
                goToSkinTab.setVisible(false);
                userSkin.setIcon(account.getMinecraftSkin());
                userSkin.setCursor(Cursor.getPredefinedCursor(Cursor.HAND_CURSOR));
                userSkin.setToolTipText(GetText.tr("Click to edit your skin"));
            }
        });
        viewModel.onAccountsNamesChanged(accounts -> {
            accountsComboBox.removeAllItems();
            accountsComboBox.addItem(new ComboItem<>(null, GetText.tr("Add An Account")));
            for (String account : accounts) {
                accountsComboBox.addItem(new ComboItem<>(null, account));
            }
        });
    }

    @Override
    public String getTitle() {
        return GetText.tr("Accounts");
    }

    @Override
    public String getAnalyticsScreenViewName() {
        return "Accounts";
    }

    @Override
    protected void createViewModel() {
        viewModel = new AccountsViewModel();
    }

    @Override
    protected void onDestroy() {
        removeAll();
        userSkin = null;
        skinButtons = null;
        goToSkinTab = null;
        accountsComboBox = null;
        deleteButton = null;
        loginWithMicrosoftButton = null;
        addOfflineAccountButton = null;
        updateUsername = null;
        reloadSkinButton = null;
        refreshAccessTokenMenuItem = null;
        updateSkin = null;
        changeSkin = null;
        contextMenu = null;
    }
}
