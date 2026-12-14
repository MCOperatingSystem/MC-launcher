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
package com.atlauncher.utils;

import java.awt.Graphics;
import java.awt.Image;
import java.awt.image.BufferedImage;
import java.io.File;
import java.io.IOException;

import javax.imageio.ImageIO;
import javax.swing.ImageIcon;

import com.atlauncher.managers.LogManager;

public class SkinUtils {
    private static final String DEFAULT_SKIN = "/assets/image/skins/default.png";

    public static ImageIcon getDefaultHead() {
        return getHead(Utils.getImage(DEFAULT_SKIN));
    }

    public static ImageIcon getHead(BufferedImage image) {
        image = normalise(image);
        boolean isNewImage = image.getHeight() == 64;

        BufferedImage head = new BufferedImage(8, 8, BufferedImage.TYPE_INT_ARGB);
        Graphics g = head.getGraphics();
        g.drawImage(image.getSubimage(8, 8, 8, 8), 0, 0, null);
        drawOverlay(g, image, isNewImage, 40, 8, 8, 8, 0, 0);
        g.dispose();

        return new ImageIcon(head.getScaledInstance(20, 20, Image.SCALE_FAST));
    }

    public static ImageIcon getHead(File file) {
        BufferedImage image = read(file);
        return getHead(image == null ? Utils.getImage(DEFAULT_SKIN) : image);
    }

    public static ImageIcon getDefaultSkin() {
        return getSkin(Utils.getImage(DEFAULT_SKIN));
    }

    public static ImageIcon getSkin(BufferedImage image) {
        image = normalise(image);

        // new skins are 64x64 and old (legacy) ones are 64x32
        boolean isNewImage = image.getHeight() == 64;
        boolean slim = isNewImage && isSlim(image);
        int armWidth = slim ? 3 : 4;

        BufferedImage skin = new BufferedImage(16, 32, BufferedImage.TYPE_INT_ARGB);
        Graphics g = skin.getGraphics();

        // head + hat
        g.drawImage(image.getSubimage(8, 8, 8, 8), 4, 0, null);
        drawOverlay(g, image, isNewImage, 40, 8, 8, 8, 4, 0);

        // body + jacket
        g.drawImage(image.getSubimage(20, 20, 8, 12), 4, 8, null);
        if (isNewImage) {
            drawOverlay(g, image, true, 20, 36, 8, 12, 4, 8);
        }

        // arms (player's right arm is on the left of the preview)
        int rightArmX = 4 - armWidth;
        BufferedImage rightArm = image.getSubimage(44, 20, armWidth, 12);
        g.drawImage(rightArm, rightArmX, 8, null);
        if (isNewImage) {
            drawOverlay(g, image, true, 44, 36, armWidth, 12, rightArmX, 8);
        }

        if (isNewImage && Utils.nonTransparentPixels(image.getSubimage(36, 52, armWidth, 12)) != 0) {
            g.drawImage(image.getSubimage(36, 52, armWidth, 12), 12, 8, null);
            drawOverlay(g, image, true, 52, 52, armWidth, 12, 12, 8);
        } else {
            g.drawImage(Utils.flipImage(rightArm), 12, 8, null);
        }

        // legs
        BufferedImage rightLeg = image.getSubimage(4, 20, 4, 12);
        g.drawImage(rightLeg, 4, 20, null);
        if (isNewImage) {
            drawOverlay(g, image, true, 4, 36, 4, 12, 4, 20);
        }

        if (isNewImage && Utils.nonTransparentPixels(image.getSubimage(20, 52, 4, 12)) != 0) {
            g.drawImage(image.getSubimage(20, 52, 4, 12), 8, 20, null);
            drawOverlay(g, image, true, 4, 52, 4, 12, 8, 20);
        } else {
            g.drawImage(Utils.flipImage(rightLeg), 8, 20, null);
        }

        g.dispose();

        return new ImageIcon(skin.getScaledInstance(128, 256, Image.SCALE_FAST));
    }

    public static ImageIcon getSkin(File file) {
        BufferedImage image = read(file);
        return getSkin(image == null ? Utils.getImage(DEFAULT_SKIN) : image);
    }

    /**
     * Draws an overlay (second layer) region. Legacy 64x32 skins often have a fully opaque hat area, which Minecraft
     * ignores, so the same is done here.
     */
    private static void drawOverlay(Graphics g, BufferedImage image, boolean isNewImage, int sx, int sy, int w,
            int h, int dx, int dy) {
        BufferedImage overlay = image.getSubimage(sx, sy, w, h);
        int opaque = Utils.nonTransparentPixels(overlay);

        if (opaque == 0 || (!isNewImage && opaque == w * h)) {
            return;
        }

        g.drawImage(overlay, dx, dy, null);
    }

    /**
     * Slim (Alex) skins have 3px wide arms, leaving the last 2 columns of the right arm area empty.
     */
    /** MC OS: if a skin image (any size) has slim arms. */
    public static boolean usesSlimArms(BufferedImage image) {
        image = normalise(image);
        return image.getHeight() == 64 && isSlim(image);
    }

    private static boolean isSlim(BufferedImage image) {
        return Utils.nonTransparentPixels(image.getSubimage(54, 20, 2, 12)) == 0;
    }

    /**
     * Scales HD skins (128x128 etc) down to the standard 64 wide size and converts to ARGB.
     */
    private static BufferedImage normalise(BufferedImage image) {
        int height = image.getWidth() == 0 ? 32 : Math.max(32, image.getHeight() * 64 / image.getWidth());
        height = height >= 64 ? 64 : 32;

        BufferedImage normalised = new BufferedImage(64, height, BufferedImage.TYPE_INT_ARGB);
        Graphics g = normalised.getGraphics();
        g.drawImage(image, 0, 0, 64, image.getWidth() == 0 ? height : image.getHeight() * 64 / image.getWidth(),
                null);
        g.dispose();

        return normalised;
    }

    private static BufferedImage read(File file) {
        try {
            return ImageIO.read(file);
        } catch (IOException e) {
            LogManager.logStackTrace(e);
            return null;
        }
    }
}
