package com.combsmith.worldchest.ui;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.ImageView;
import android.widget.TextView;

import com.combsmith.worldchest.R;
import com.combsmith.worldchest.domain.WorldPreview;

import java.time.ZoneId;
import java.util.List;
import java.util.Locale;

/** Shows worlds the way Minecraft lists them: picture, name, and when they were last played. */
final class WorldPreviewAdapter extends ArrayAdapter<WorldPreview> {
    private static final int TARGET_WIDTH_PX = 320;

    WorldPreviewAdapter(Context context, List<WorldPreview> worlds) {
        super(context, R.layout.item_world, worlds);
    }

    @Override
    public View getView(int position, View convertView, ViewGroup parent) {
        View row = convertView != null
                ? convertView
                : LayoutInflater.from(getContext()).inflate(R.layout.item_world, parent, false);
        WorldPreview world = getItem(position);
        if (world == null) {
            return row;
        }
        ((TextView) row.findViewById(R.id.world_name)).setText(world.name());
        ((TextView) row.findViewById(R.id.world_details))
                .setText(world.details(ZoneId.systemDefault(), Locale.getDefault())
                        + "\n" + world.worldId());
        ((ImageView) row.findViewById(R.id.world_icon)).setImageBitmap(decode(world.icon()));
        return row;
    }

    /** Null when there is no readable picture, which leaves the plain background. */
    private static Bitmap decode(byte[] icon) {
        if (icon == null) {
            return null;
        }
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(icon, 0, icon.length, options);
        int sample = 1;
        while (options.outWidth / (sample * 2) >= TARGET_WIDTH_PX) {
            sample *= 2;
        }
        options.inJustDecodeBounds = false;
        options.inSampleSize = sample;
        return BitmapFactory.decodeByteArray(icon, 0, icon.length, options);
    }
}
