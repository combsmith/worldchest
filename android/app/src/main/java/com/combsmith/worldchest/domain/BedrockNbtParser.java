package com.combsmith.worldchest.domain;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CharsetDecoder;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** Pure Java reader, writer, and metadata extractor for Bedrock little-endian level.dat. */
public final class BedrockNbtParser {
    public static final int HEADER_SIZE = 8;
    public static final int MAX_PAYLOAD_BYTES = 16 * 1024 * 1024;
    private static final int MAX_DEPTH = 64;
    private static final int MAX_STRING_BYTES = 65_535;
    private static final int MAX_COLLECTION_LEN = 1_000_000;

    private static final int TAG_END = 0;
    private static final int TAG_BYTE = 1;
    private static final int TAG_SHORT = 2;
    private static final int TAG_INT = 3;
    private static final int TAG_LONG = 4;
    private static final int TAG_FLOAT = 5;
    private static final int TAG_DOUBLE = 6;
    private static final int TAG_BYTE_ARRAY = 7;
    private static final int TAG_STRING = 8;
    private static final int TAG_LIST = 9;
    private static final int TAG_COMPOUND = 10;
    private static final int TAG_INT_ARRAY = 11;
    private static final int TAG_LONG_ARRAY = 12;

    public record MetadataResult(WorldMetadata metadata, List<String> warnings) {
    }

    private static final class BufferReader {
        private final byte[] data;
        private int offset;

        BufferReader(byte[] data, int start) {
            this.data = data;
            this.offset = start;
        }

        int offset() {
            return offset;
        }

        private byte[] readBytes(int count) {
            if (count < 0 || count > data.length - offset) {
                throw new UnsafeArchiveException(
                        "Unexpected end of level.dat payload at offset " + offset
                                + " (needed " + count + " bytes)");
            }
            byte[] chunk = new byte[count];
            System.arraycopy(data, offset, chunk, 0, count);
            offset += count;
            return chunk;
        }

        private int readU8() {
            return readBytes(1)[0] & 0xFF;
        }

        private int readU16() {
            ByteBuffer bb = ByteBuffer.wrap(readBytes(2)).order(ByteOrder.LITTLE_ENDIAN);
            return bb.getShort() & 0xFFFF;
        }

        private int readI32() {
            return ByteBuffer.wrap(readBytes(4)).order(ByteOrder.LITTLE_ENDIAN).getInt();
        }

        private byte readI8() {
            return readBytes(1)[0];
        }

        private short readI16() {
            return ByteBuffer.wrap(readBytes(2)).order(ByteOrder.LITTLE_ENDIAN).getShort();
        }

        private long readI64() {
            return ByteBuffer.wrap(readBytes(8)).order(ByteOrder.LITTLE_ENDIAN).getLong();
        }

        private float readF32() {
            return ByteBuffer.wrap(readBytes(4)).order(ByteOrder.LITTLE_ENDIAN).getFloat();
        }

        private double readF64() {
            return ByteBuffer.wrap(readBytes(8)).order(ByteOrder.LITTLE_ENDIAN).getDouble();
        }

        private String readString() {
            int length = readU16();
            byte[] raw = readBytes(length);
            CharsetDecoder decoder = StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT);
            try {
                return decoder.decode(ByteBuffer.wrap(raw)).toString();
            } catch (CharacterCodingException exc) {
                throw new UnsafeArchiveException(
                        "Invalid UTF-8 in NBT string at offset " + (offset - length), exc);
            }
        }

        private static void checkCollectionLen(int count, String label) {
            if (count > MAX_COLLECTION_LEN) {
                throw new UnsafeArchiveException(
                        label + " length " + count + " exceeds maximum of " + MAX_COLLECTION_LEN);
            }
        }

        private byte[] readByteArray() {
            int count = readI32();
            if (count < 0) {
                throw new UnsafeArchiveException("Negative TAG_Byte_Array length: " + count);
            }
            checkCollectionLen(count, "TAG_Byte_Array");
            return readBytes(count);
        }

        private List<Integer> readIntArray() {
            int count = readI32();
            if (count < 0) {
                throw new UnsafeArchiveException("Negative TAG_Int_Array length: " + count);
            }
            checkCollectionLen(count, "TAG_Int_Array");
            ByteBuffer bb = ByteBuffer.wrap(readBytes(count * 4)).order(ByteOrder.LITTLE_ENDIAN);
            List<Integer> values = new ArrayList<>(count);
            for (int i = 0; i < count; i++) {
                values.add(bb.getInt());
            }
            return values;
        }

        private List<Long> readLongArray() {
            int count = readI32();
            if (count < 0) {
                throw new UnsafeArchiveException("Negative TAG_Long_Array length: " + count);
            }
            checkCollectionLen(count, "TAG_Long_Array");
            ByteBuffer bb = ByteBuffer.wrap(readBytes(count * 8)).order(ByteOrder.LITTLE_ENDIAN);
            List<Long> values = new ArrayList<>(count);
            for (int i = 0; i < count; i++) {
                values.add(bb.getLong());
            }
            return values;
        }

        private List<Object> readList(int depth) {
            if (depth > MAX_DEPTH) {
                throw new UnsafeArchiveException(
                        "NBT nesting depth exceeds maximum of " + MAX_DEPTH);
            }
            int elemType = readU8();
            int count = readI32();
            if (count < 0) {
                throw new UnsafeArchiveException("Negative TAG_List length: " + count);
            }
            checkCollectionLen(count, "TAG_List");
            if (elemType < TAG_END || elemType > TAG_LONG_ARRAY) {
                throw new UnsafeArchiveException("Unknown NBT tag id in list: " + elemType);
            }
            if (count == 0) {
                return List.of();
            }
            if (elemType == TAG_END) {
                throw new UnsafeArchiveException("Non-empty TAG_List cannot use TAG_End elements");
            }
            if (count > data.length - offset) {
                throw new UnsafeArchiveException(
                        "TAG_List length " + count + " exceeds remaining payload bytes");
            }
            List<Object> items = new ArrayList<>(count);
            for (int i = 0; i < count; i++) {
                items.add(readTagValue(elemType, depth));
            }
            return items;
        }

        Map<String, Object> readCompound(int depth) {
            if (depth > MAX_DEPTH) {
                throw new UnsafeArchiveException(
                        "NBT nesting depth exceeds maximum of " + MAX_DEPTH);
            }
            Map<String, Object> result = new LinkedHashMap<>();
            int entryCount = 0;
            while (true) {
                if (offset >= data.length) {
                    throw new UnsafeArchiveException("NBT compound is unterminated (missing TAG_End)");
                }
                int tagId = readU8();
                if (tagId == TAG_END) {
                    return result;
                }
                entryCount++;
                checkCollectionLen(entryCount, "TAG_Compound");
                String name = readString();
                result.put(name, readTagValue(tagId, depth));
            }
        }

        private Object readTagValue(int tagId, int depth) {
            return switch (tagId) {
                case TAG_BYTE -> (int) readI8();
                case TAG_SHORT -> (int) readI16();
                case TAG_INT -> readI32();
                case TAG_LONG -> readI64();
                case TAG_FLOAT -> readF32();
                case TAG_DOUBLE -> readF64();
                case TAG_BYTE_ARRAY -> readByteArray();
                case TAG_STRING -> readString();
                case TAG_LIST -> readList(depth + 1);
                case TAG_COMPOUND -> readCompound(depth + 1);
                case TAG_INT_ARRAY -> readIntArray();
                case TAG_LONG_ARRAY -> readLongArray();
                default -> throw new UnsafeArchiveException("Unknown NBT tag id: " + tagId);
            };
        }
    }

    private BedrockNbtParser() {
    }

    public static Map<String, Object> parseBedrockLevelDat(byte[] data) {
        if (data == null || data.length < HEADER_SIZE) {
            int len = data == null ? 0 : data.length;
            throw new UnsafeArchiveException(
                    "level.dat header is truncated (" + len + " bytes; expected at least "
                            + HEADER_SIZE + ")");
        }
        ByteBuffer header = ByteBuffer.wrap(data, 0, HEADER_SIZE).order(ByteOrder.LITTLE_ENDIAN);
        header.getInt();
        long payloadLength = Integer.toUnsignedLong(header.getInt());
        if (payloadLength > MAX_PAYLOAD_BYTES) {
            throw new UnsafeArchiveException(
                    "level.dat payload length " + payloadLength
                            + " exceeds maximum of " + MAX_PAYLOAD_BYTES);
        }
        int actualPayload = data.length - HEADER_SIZE;
        if (actualPayload < payloadLength) {
            throw new UnsafeArchiveException(
                    "level.dat payload is truncated (got " + actualPayload
                            + " bytes, header says " + payloadLength + ")");
        }
        if (actualPayload > payloadLength) {
            throw new UnsafeArchiveException(
                    "level.dat has trailing bytes beyond declared payload length (got "
                            + actualPayload + ", header says " + payloadLength + ")");
        }

        BufferReader reader = new BufferReader(data, HEADER_SIZE);
        int rootTagId = reader.readU8();
        if (rootTagId != TAG_COMPOUND) {
            throw new UnsafeArchiveException(
                    "level.dat root tag must be TAG_Compound, got " + rootTagId);
        }
        reader.readString();
        Map<String, Object> root = reader.readCompound(0);
        if (reader.offset() != data.length) {
            throw new UnsafeArchiveException(
                    "level.dat has trailing unconsumed bytes ("
                            + (data.length - reader.offset()) + " remaining)");
        }
        return root;
    }

    public static byte[] buildBedrockLevelDat(
            String levelName,
            int[] minCompatibleVersion,
            int[] lastOpenedVersion,
            long lastPlayed,
            int gameType,
            long randomSeed,
            Map<String, Boolean> experiments,
            int storageVersion) {
        int[] opened = lastOpenedVersion == null ? minCompatibleVersion : lastOpenedVersion;
        ByteArrayOutputStream payload = new ByteArrayOutputStream();
        payload.write(TAG_COMPOUND);
        writeNbtString(payload, "");
        writeTagString(payload, "LevelName", levelName);
        writeTagIntList(payload, "MinimumCompatibleClientVersion", minCompatibleVersion);
        writeTagIntList(payload, "lastOpenedWithVersion", opened);
        writeTagLong(payload, "LastPlayed", lastPlayed);
        writeTagInt(payload, "GameType", gameType);
        writeTagLong(payload, "RandomSeed", randomSeed);
        if (experiments != null) {
            payload.write(TAG_COMPOUND);
            writeNbtString(payload, "experiments");
            for (Map.Entry<String, Boolean> entry : experiments.entrySet()) {
                payload.write(TAG_BYTE);
                writeNbtString(payload, entry.getKey());
                payload.write(Boolean.TRUE.equals(entry.getValue()) ? 1 : 0);
            }
            payload.write(TAG_END);
        }
        payload.write(TAG_END);
        byte[] payloadBytes = payload.toByteArray();
        ByteBuffer out = ByteBuffer.allocate(HEADER_SIZE + payloadBytes.length)
                .order(ByteOrder.LITTLE_ENDIAN);
        out.putInt(storageVersion);
        out.putInt(payloadBytes.length);
        out.put(payloadBytes);
        return out.array();
    }

    private static void writeNbtString(ByteArrayOutputStream out, String value) {
        byte[] encoded = value.getBytes(StandardCharsets.UTF_8);
        if (encoded.length > MAX_STRING_BYTES) {
            throw new IllegalArgumentException("NBT string exceeds " + MAX_STRING_BYTES + " bytes");
        }
        ByteBuffer lenBuf = ByteBuffer.allocate(2).order(ByteOrder.LITTLE_ENDIAN);
        lenBuf.putShort((short) encoded.length);
        byte[] lenBytes = lenBuf.array();
        out.write(lenBytes, 0, lenBytes.length);
        out.write(encoded, 0, encoded.length);
    }

    private static void writeTagString(ByteArrayOutputStream out, String name, String value) {
        out.write(TAG_STRING);
        writeNbtString(out, name);
        writeNbtString(out, value);
    }

    private static void writeTagInt(ByteArrayOutputStream out, String name, int value) {
        out.write(TAG_INT);
        writeNbtString(out, name);
        ByteBuffer buf = ByteBuffer.allocate(4).order(ByteOrder.LITTLE_ENDIAN);
        buf.putInt(value);
        byte[] arr = buf.array();
        out.write(arr, 0, arr.length);
    }

    private static void writeTagLong(ByteArrayOutputStream out, String name, long value) {
        out.write(TAG_LONG);
        writeNbtString(out, name);
        ByteBuffer buf = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN);
        buf.putLong(value);
        byte[] arr = buf.array();
        out.write(arr, 0, arr.length);
    }

    private static void writeTagIntList(ByteArrayOutputStream out, String name, int[] values) {
        out.write(TAG_LIST);
        writeNbtString(out, name);
        out.write(TAG_INT);
        ByteBuffer buf = ByteBuffer.allocate(4 + values.length * 4).order(ByteOrder.LITTLE_ENDIAN);
        buf.putInt(values.length);
        for (int value : values) {
            buf.putInt(value);
        }
        byte[] arr = buf.array();
        out.write(arr, 0, arr.length);
    }

    private static BedrockVersion extractVersion(Object raw) {
        if (!(raw instanceof List<?> list) || list.isEmpty() || list.size() > 5) {
            return null;
        }
        int[] parts = new int[list.size()];
        for (int i = 0; i < list.size(); i++) {
            Object item = list.get(i);
            if (!(item instanceof Integer val) || val < 0) {
                return null;
            }
            parts[i] = val;
        }
        return new BedrockVersion(parts);
    }

    private static Long extractLong(Object raw) {
        if (raw instanceof Long val) {
            return val;
        }
        if (raw instanceof Integer val) {
            return val.longValue();
        }
        return null;
    }

    private static Integer extractInt(Object raw) {
        return raw instanceof Integer val ? val : null;
    }

    private static String decodeFallbackName(Map<String, byte[]> worldFiles) {
        byte[] fallbackBytes = worldFiles.get("levelname.txt");
        if (fallbackBytes == null) {
            return null;
        }
        CharsetDecoder decoder = StandardCharsets.UTF_8.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT);
        try {
            String decoded = PyText.strip(decoder.decode(ByteBuffer.wrap(fallbackBytes)).toString());
            return decoded.isEmpty() ? null : decoded;
        } catch (CharacterCodingException exc) {
            return null;
        }
    }

    private static String resolveLevelName(
            String worldId,
            Map<String, Object> root,
            Map<String, byte[]> worldFiles,
            List<String> warnings) {
        Object rawName = root.get("LevelName");
        String sibling = decodeFallbackName(worldFiles);
        if (rawName instanceof String name && !PyText.strip(name).isEmpty()) {
            if (sibling != null && !sibling.equals(PyText.strip(name))) {
                warnings.add("World '" + worldId + "': LevelName '" + name
                        + "' differs from levelname.txt '" + sibling + "'; using LevelName.");
            }
            return name;
        }
        if (sibling != null) {
            return sibling;
        }
        return worldId;
    }

    public static boolean isBlankWorldTitle(Map<String, Object> parsedLevelDat, byte[] levelnameBytes) {
        Object rawName = parsedLevelDat.get("LevelName");
        if (rawName instanceof String name && !PyText.strip(name).isEmpty()) {
            return false;
        }
        if (levelnameBytes != null) {
            CharsetDecoder decoder = StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT);
            try {
                if (!PyText.strip(decoder.decode(ByteBuffer.wrap(levelnameBytes)).toString()).isEmpty()) {
                    return false;
                }
            } catch (CharacterCodingException ignored) {
                return true;
            }
        }
        return true;
    }

    public static WorldMetadata extractWorldMetadata(String worldId, Map<String, byte[]> worldFiles) {
        return extractWorldMetadataWithWarnings(worldId, worldFiles).metadata();
    }

    public static MetadataResult extractWorldMetadataWithWarnings(
            String worldId, Map<String, byte[]> worldFiles) {
        byte[] levelDat = worldFiles.get("level.dat");
        if (levelDat == null) {
            throw new UnsafeArchiveException("World '" + worldId + "' is missing required level.dat");
        }
        List<String> warnings = new ArrayList<>();
        Map<String, Object> root;
        try {
            root = parseBedrockLevelDat(levelDat);
        } catch (UnsafeArchiveException exc) {
            warnings.add("World '" + worldId + "': level.dat could not be parsed ("
                    + exc.getMessage() + "); falling back to levelname.txt or folder ID.");
            root = Map.of();
        }
        String levelName = resolveLevelName(worldId, root, worldFiles, warnings);
        Integer gameTypeRaw = extractInt(root.get("GameType"));
        boolean hasExperiments = hasEnabledExperiment(root.get("experiments"));
        long totalBytes = 0L;
        int ldbCount = 0;
        for (Map.Entry<String, byte[]> entry : worldFiles.entrySet()) {
            totalBytes += entry.getValue().length;
            if (entry.getKey().toLowerCase(Locale.ROOT).endsWith(".ldb")) {
                ldbCount++;
            }
        }
        WorldMetadata metadata = new WorldMetadata(
                worldId,
                levelName,
                extractVersion(root.get("MinimumCompatibleClientVersion")),
                extractVersion(root.get("lastOpenedWithVersion")),
                extractLong(root.get("LastPlayed")),
                gameTypeRaw != null ? GameMode.fromInt(gameTypeRaw) : GameMode.UNKNOWN,
                totalBytes,
                worldFiles.size(),
                ldbCount,
                "my world".equalsIgnoreCase(PyText.strip(levelName)),
                hasExperiments);
        return new MetadataResult(metadata, List.copyOf(warnings));
    }

    private static boolean hasEnabledExperiment(Object rawExperiments) {
        if (!(rawExperiments instanceof Map<?, ?> map)) {
            return false;
        }
        for (Object value : map.values()) {
            if (value instanceof Boolean b && b) {
                return true;
            }
            if (value instanceof Number n && n.longValue() != 0L) {
                return true;
            }
        }
        return false;
    }
}
