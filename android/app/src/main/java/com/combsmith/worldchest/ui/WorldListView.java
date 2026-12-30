package com.combsmith.worldchest.ui;

import android.content.Context;
import android.util.AttributeSet;
import android.widget.ListView;

/**
 * A list that scrolls inside the page. It grows to about four rows and then reuses them, so a
 * library with hundreds of worlds never has all its pictures in memory.
 */
public final class WorldListView extends ListView {
    private static final int MAX_HEIGHT_DP = 320;

    public WorldListView(Context context, AttributeSet attrs) {
        super(context, attrs);
        // Without this the page takes over every vertical drag that starts on the list.
        setNestedScrollingEnabled(true);
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        // The page offers unlimited height, for which a ListView would measure one row only.
        int maxHeight = Math.round(MAX_HEIGHT_DP * getResources().getDisplayMetrics().density);
        super.onMeasure(widthMeasureSpec, MeasureSpec.makeMeasureSpec(maxHeight, MeasureSpec.AT_MOST));
    }
}
