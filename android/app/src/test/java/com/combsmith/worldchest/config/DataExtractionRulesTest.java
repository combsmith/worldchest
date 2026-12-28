package com.combsmith.worldchest.config;

import static org.junit.Assert.assertEquals;

import java.io.File;
import java.util.Set;
import java.util.TreeSet;
import javax.xml.parsers.DocumentBuilderFactory;
import org.junit.Test;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;

/** The ADB private key and consent settings must never leave the device in a backup or transfer. */
public class DataExtractionRulesTest {
    private static final Set<String> ALL_DOMAINS = Set.of(
            "root", "file", "database", "sharedpref", "external",
            "device_root", "device_file", "device_database", "device_sharedpref");

    private static Element parse(String path) throws Exception {
        return DocumentBuilderFactory.newInstance().newDocumentBuilder()
                .parse(new File(path)).getDocumentElement();
    }

    @Test
    public void manifestReferencesTheRules() throws Exception {
        Element app = (Element) parse("src/main/AndroidManifest.xml")
                .getElementsByTagName("application").item(0);
        assertEquals("false", app.getAttribute("android:allowBackup"));
        assertEquals("@xml/data_extraction_rules", app.getAttribute("android:dataExtractionRules"));
    }

    @Test
    public void everyDomainIsExcludedFromCloudBackupAndDeviceTransfer() throws Exception {
        Element rules = parse("src/main/res/xml/data_extraction_rules.xml");
        for (String section : Set.of("cloud-backup", "device-transfer")) {
            Element element = (Element) rules.getElementsByTagName(section).item(0);
            assertEquals(section, 0, element.getElementsByTagName("include").getLength());
            NodeList excludes = element.getElementsByTagName("exclude");
            Set<String> domains = new TreeSet<>();
            for (int i = 0; i < excludes.getLength(); i++) {
                Element exclude = (Element) excludes.item(i);
                assertEquals(section, ".", exclude.getAttribute("path"));
                domains.add(exclude.getAttribute("domain"));
            }
            assertEquals(section, new TreeSet<>(ALL_DOMAINS), domains);
        }
    }
}
