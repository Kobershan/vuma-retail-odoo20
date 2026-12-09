package com.vumaretail.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.vumaretail.app.ui.VumaApp
import com.vumaretail.app.ui.theme.VumaTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            VumaTheme {
                VumaApp()
            }
        }
    }
}
