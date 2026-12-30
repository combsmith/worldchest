package com.combsmith.worldchest.vault;

import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;

import com.combsmith.worldchest.domain.WorldChestException;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.LinkedHashMap;
import java.util.Map;

/** Production DocumentNodeOps backed by Android DocumentsContract and ContentResolver. */
public final class AndroidSafDocumentNodeOps implements DocumentNodeOps {
    private final ContentResolver resolver;
    private final Uri treeUri;
    private final DocRef rootRef;

    public AndroidSafDocumentNodeOps(ContentResolver resolver, Uri treeUri) {
        this.resolver = resolver;
        this.treeUri = treeUri;
        String rootDocId = DocumentsContract.getTreeDocumentId(treeUri);
        Uri rootUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, rootDocId);
        this.rootRef = new DocRef(rootUri.toString(), "", true);
    }

    @Override
    public DocRef root() {
        return rootRef;
    }

    @Override
    public Map<String, DocRef> listDir(DocRef dir) {
        Map<String, DocRef> out = new LinkedHashMap<>();
        String parentDocId = DocumentsContract.getDocumentId(Uri.parse(dir.uri()));
        Uri childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, parentDocId);
        String[] projection = {
                DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                DocumentsContract.Document.COLUMN_MIME_TYPE
        };
        try (Cursor cursor = resolver.query(childrenUri, projection, null, null, null)) {
            if (cursor == null) {
                throw new WorldChestException(
                        "SAF provider returned no listing for directory: " + dir.name());
            }
            while (cursor.moveToNext()) {
                String docId = cursor.getString(0);
                String name = cursor.getString(1);
                String mime = cursor.getString(2);
                boolean isDir = DocumentsContract.Document.MIME_TYPE_DIR.equals(mime);
                Uri docUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, docId);
                out.put(name, new DocRef(docUri.toString(), name, isDir));
            }
        } catch (RuntimeException exc) {
            throw new WorldChestException("Failed to list SAF directory: " + exc.getMessage(), exc);
        }
        return out;
    }

    @Override
    public DocRef createDir(DocRef parent, String name) {
        return createDocument(parent, DocumentsContract.Document.MIME_TYPE_DIR, name, true);
    }

    @Override
    public DocRef createFile(DocRef parent, String mimeType, String name) {
        return createDocument(parent, mimeType, name, false);
    }

    private DocRef createDocument(DocRef parent, String mimeType, String name, boolean isDir) {
        try {
            Uri created = DocumentsContract.createDocument(
                    resolver, Uri.parse(parent.uri()), mimeType, name);
            if (created == null) {
                throw new WorldChestException("SAF failed to create document: " + name);
            }
            String trackedName = SafDocumentNameGuard.requireExactName(
                    name, queryDisplayName(created),
                    () -> DocumentsContract.deleteDocument(resolver, created));
            return new DocRef(created.toString(), trackedName, isDir);
        } catch (WorldChestException exc) {
            throw exc;
        } catch (IOException | RuntimeException exc) {
            throw new WorldChestException("Failed to create SAF document " + name, exc);
        }
    }

    @Override
    public byte[] readDoc(DocRef file) {
        try (InputStream in = resolver.openInputStream(Uri.parse(file.uri()));
             ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            if (in == null) {
                throw new WorldChestException("SAF returned null input stream for " + file.name());
            }
            byte[] buf = new byte[16 * 1024];
            int n;
            while ((n = in.read(buf)) >= 0) {
                out.write(buf, 0, n);
            }
            return out.toByteArray();
        } catch (IOException | RuntimeException exc) {
            throw new WorldChestException("Failed to read SAF document " + file.name(), exc);
        }
    }

    @Override
    public byte[] readDocBounded(DocRef file, long maxBytes) {
        try (InputStream in = resolver.openInputStream(Uri.parse(file.uri()));
             ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            if (in == null) {
                throw new WorldChestException("SAF returned null input stream for " + file.name());
            }
            byte[] buf = new byte[16 * 1024];
            long total = 0L;
            int n;
            while ((n = in.read(buf)) >= 0) {
                total += n;
                if (total > maxBytes) {
                    return null;
                }
                out.write(buf, 0, n);
            }
            return out.toByteArray();
        } catch (IOException | RuntimeException exc) {
            throw new WorldChestException("Failed to read SAF document " + file.name(), exc);
        }
    }

    private String queryDisplayName(Uri docUri) {
        try (Cursor cursor = resolver.query(
                docUri,
                new String[]{DocumentsContract.Document.COLUMN_DISPLAY_NAME},
                null,
                null,
                null)) {
            if (cursor != null && cursor.moveToFirst()) {
                return cursor.getString(0);
            }
        } catch (RuntimeException ignored) {
            // Name unavailable; SafDocumentNameGuard falls back to the requested name.
            return null;
        }
        return null;
    }

    @Override
    public boolean deleteDoc(DocRef file) {
        try {
            return DocumentsContract.deleteDocument(resolver, Uri.parse(file.uri()));
        } catch (IOException | RuntimeException ignored) {
            return false;
        }
    }

    @Override
    public void writeDocTruncate(DocRef file, byte[] bytes) {
        try (OutputStream out = resolver.openOutputStream(Uri.parse(file.uri()), "wt")) {
            if (out == null) {
                throw new WorldChestException("SAF returned null output stream for " + file.name());
            }
            out.write(bytes);
            out.flush();
        } catch (IOException | RuntimeException exc) {
            throw new WorldChestException("Failed to write SAF document " + file.name(), exc);
        }
    }
}
