package com.combsmith.worldchest.domain;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Brand compliance constants and copy validation matching src/worldchest/brand.py. */
public final class BrandCompliance {
    public static final String BRAND_NAME = "WorldChest";
    public static final String SECONDARY_TAGLINE =
            "Backup, restore, and version history for Minecraft Bedrock worlds";
    public static final String OFFICIAL_DISCLAIMER =
            "NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.";
    public static final String PUBLISHER_NAME = "CombSmith LLC";
    public static final String SUPPORT_EMAIL = "support@combsmith.com";
    public static final String CANONICAL_SITE_URL = "https://worldchest.combsmith.com/";

    private static final Pattern PROHIBITED_BRAND_COMPOUND = Pattern.compile(
            "\\bminecraft[ \\t_-]*worldchest\\b|\\bworldchest[ \\t_-]*minecraft\\b",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern HOST_TOKEN = Pattern.compile(
            "(?<![a-z0-9._-])(?<prefix>https?://|@)?(?<host>[a-z0-9-]+(?:\\.[a-z0-9-]+)+)",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern HANDLE_TOKEN = Pattern.compile(
            "(?<![a-z0-9._-])@(?<handle>[a-z0-9._-]+)",
            Pattern.CASE_INSENSITIVE);
    private static final Set<String> COMMON_TLDS = Set.of(
            "com", "app", "net", "org", "io", "dev", "co", "gg", "ai", "xyz",
            "me", "us", "uk", "ca", "edu", "gov", "info", "biz", "tech", "cloud",
            "online", "site", "store", "tools");

    private BrandCompliance() {
    }

    public static String formatBrandBanner() {
        return BRAND_NAME + " - " + SECONDARY_TAGLINE + "\n"
                + OFFICIAL_DISCLAIMER + "\n"
                + "Published by " + PUBLISHER_NAME + " | Contact: " + SUPPORT_EMAIL
                + " | " + CANONICAL_SITE_URL;
    }

    public static List<String> validateBrandCopy(String text, boolean requirePublisherContact) {
        List<String> violations = new ArrayList<>();
        if (!text.contains(OFFICIAL_DISCLAIMER)) {
            violations.add("missing official non-affiliation disclaimer");
        }
        if (PROHIBITED_BRAND_COMPOUND.matcher(text).find()) {
            violations.add("prohibited 'Minecraft' prefix or compound with WorldChest brand name");
        }
        if (hasProhibitedDomain(text)) {
            violations.add("prohibited 'Minecraft' used inside a domain name or handle");
        }
        if (hasProhibitedHandle(text)) {
            violations.add("prohibited 'Minecraft' handle starting with @");
        }
        if (requirePublisherContact) {
            if (!text.contains(PUBLISHER_NAME)) {
                violations.add("missing publisher name (" + PUBLISHER_NAME + ")");
            }
            if (!text.contains(SUPPORT_EMAIL)) {
                violations.add("missing direct contact email (" + SUPPORT_EMAIL + ")");
            }
        }
        return violations;
    }

    private static boolean hasProhibitedDomain(String text) {
        Matcher matcher = HOST_TOKEN.matcher(text);
        while (matcher.find()) {
            String host = matcher.group("host").toLowerCase(Locale.ROOT);
            String[] labels = host.split("\\.");
            String tld = labels[labels.length - 1];
            boolean hasPrefix = matcher.group("prefix") != null;
            if (hasPrefix || COMMON_TLDS.contains(tld)) {
                for (int i = 0; i < labels.length - 1; i++) {
                    if (labels[i].contains("minecraft")) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static boolean hasProhibitedHandle(String text) {
        Matcher matcher = HANDLE_TOKEN.matcher(text);
        while (matcher.find()) {
            if (matcher.group("handle").toLowerCase(Locale.ROOT).contains("minecraft")) {
                return true;
            }
        }
        return false;
    }
}
