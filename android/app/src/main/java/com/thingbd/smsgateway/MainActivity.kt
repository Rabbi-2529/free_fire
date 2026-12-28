package com.thingbd.smsgateway

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.thingbd.smsgateway.clearPairing
import com.thingbd.smsgateway.pairedDeviceId
import com.thingbd.smsgateway.deviceName
import com.thingbd.smsgateway.isPaired
import com.thingbd.smsgateway.serverUrl
import com.thingbd.smsgateway.databinding.ActivityMainBinding
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

class MainActivity : AppCompatActivity() {

    private lateinit var b: ActivityMainBinding

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { render() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        b = ActivityMainBinding.inflate(layoutInflater)
        setContentView(b.root)

        b.btnPermissions.setOnClickListener { requestPerms() }
        b.btnPair.setOnClickListener { doPair() }
        b.btnPing.setOnClickListener { doPing() }
        b.btnUnpair.setOnClickListener {
            clearPairing(); render(); toast("Unpaired")
        }
        requestPerms()
    }

    override fun onResume() { super.onResume(); render() }

    private fun neededPerms(): List<String> {
        val perms = mutableListOf(
            Manifest.permission.RECEIVE_SMS,
            Manifest.permission.READ_SMS,
            Manifest.permission.SEND_SMS,          // auto-reply
            Manifest.permission.READ_PHONE_STATE,  // pick SIM on dual-SIM
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            perms.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        return perms
    }

    private fun smsGranted(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.RECEIVE_SMS) == PackageManager.PERMISSION_GRANTED &&
        ContextCompat.checkSelfPermission(this, Manifest.permission.READ_SMS) == PackageManager.PERMISSION_GRANTED

    private fun requestPerms() {
        val missing = neededPerms().filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) permissionLauncher.launch(missing.toTypedArray()) else render()
    }

    /** Accepts a raw code, or the QR JSON {"server":..,"code":..} pasted into the code box. */
    private fun doPair() {
        var server = b.inServer.text.toString().trim()
        var code = b.inCode.text.toString().trim()
        val name = b.inName.text.toString().trim()

        if (code.startsWith("{")) {
            runCatching {
                val j = JSONObject(code)
                if (server.isEmpty()) server = j.optString("server")
                code = j.optString("code")
            }
        }
        if (server.isEmpty() || code.isEmpty()) { toast("Enter server URL and pairing code"); return }

        b.btnPair.isEnabled = false
        lifecycleScope.launch {
            val res = withContext(Dispatchers.IO) {
                ApiClient(this@MainActivity).pair(server, code, Build.MODEL ?: "", "")
            }
            b.btnPair.isEnabled = true
            if (res.ok) {
                if (name.isNotEmpty()) this@MainActivity.deviceName = name
                HeartbeatWorker.schedule(this@MainActivity)
                ForwardWorker.enqueue(this@MainActivity)
                toast("Paired successfully")
            } else {
                toast("Pairing failed: ${res.error}")
            }
            render()
        }
    }

    private fun doPing() {
        lifecycleScope.launch {
            val ok = withContext(Dispatchers.IO) { ApiClient(this@MainActivity).ping() }
            toast(if (ok) "Server reachable ✓" else "Ping failed")
        }
    }

    private fun render() {
        val paired = isPaired()
        b.groupPair.visibility = if (paired) android.view.View.GONE else android.view.View.VISIBLE
        b.groupStatus.visibility = if (paired) android.view.View.VISIBLE else android.view.View.GONE

        b.txtPerm.text = if (smsGranted()) "SMS permission: granted ✓" else "SMS permission: NOT granted ✗"
        b.btnPermissions.visibility = if (smsGranted()) android.view.View.GONE else android.view.View.VISIBLE

        if (paired) {
            b.txtStatus.text = buildString {
                append("Paired ✓\n\n")
                append("Server: ${serverUrl}\n")
                append("Device ID: ${pairedDeviceId}\n")
                append(if (smsGranted()) "Forwarding incoming SMS." else "Grant SMS permission to forward.")
            }
        }
    }

    private fun toast(s: String) = Toast.makeText(this, s, Toast.LENGTH_SHORT).show()
}
