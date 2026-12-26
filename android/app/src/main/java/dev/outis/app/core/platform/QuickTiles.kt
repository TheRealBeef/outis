package dev.outis.app.core.platform

import android.annotation.SuppressLint
import android.app.PendingIntent
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import dev.outis.app.feature.widgets.QuickCaptureActivity

/** Quick Settings tiles: both open the small QuickCaptureActivity composer straight away. */
abstract class CaptureTileService(private val mode: String) : TileService() {
    override fun onStartListening() {
        qsTile?.apply { state = Tile.STATE_INACTIVE; updateTile() }
    }

    @SuppressLint("StartActivityAndCollapseDeprecated")
    override fun onClick() {
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse("${QuickCaptureActivity.SCHEME}://$mode"), this, QuickCaptureActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (Build.VERSION.SDK_INT >= 34) {
            val pi = PendingIntent.getActivity(this, mode.hashCode(), intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            startActivityAndCollapse(pi)
        } else {
            @Suppress("DEPRECATION")
            startActivityAndCollapse(intent)
        }
    }
}

class NewChatTileService : CaptureTileService(QuickCaptureActivity.MODE_CHAT)
class QuickTaskTileService : CaptureTileService(QuickCaptureActivity.MODE_TASK)
