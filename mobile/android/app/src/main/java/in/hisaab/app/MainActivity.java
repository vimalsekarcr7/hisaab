package in.hisaab.app;

import android.Manifest;
import android.content.pm.PackageManager;
import android.os.Bundle;
import androidx.activity.EdgeToEdge;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import com.getcapacitor.BridgeActivity;
import java.util.ArrayList;
import java.util.List;

/**
 * Hisaab shell. The WebView loads the live site (capacitor.config.json server.url).
 *
 * Microphone and camera: Capacitor's BridgeWebChromeClient already answers the WebView
 * PermissionRequest for getUserMedia (AUDIO_CAPTURE -> RECORD_AUDIO + MODIFY_AUDIO_SETTINGS,
 * VIDEO_CAPTURE -> CAMERA) and for <input type=file capture> (CAMERA), and shows the Android
 * runtime prompt on first use. We additionally ask once at first launch so the worker is not
 * surprised by a system dialog in the middle of recording a wage entry.
 *
 * Back button: BridgeActivity sends it to WebView history (goBack) and only then closes the app.
 */
public class MainActivity extends BridgeActivity {

    private static final int REQ_FIRST_LAUNCH = 4101;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        askMediaPermissionsOnce();
    }

    private void askMediaPermissionsOnce() {
        List<String> missing = new ArrayList<>();
        for (String p : new String[] {Manifest.permission.RECORD_AUDIO, Manifest.permission.CAMERA}) {
            if (ContextCompat.checkSelfPermission(this, p) != PackageManager.PERMISSION_GRANTED) {
                missing.add(p);
            }
        }
        if (!missing.isEmpty()) {
            ActivityCompat.requestPermissions(this, missing.toArray(new String[0]), REQ_FIRST_LAUNCH);
        }
    }
}
