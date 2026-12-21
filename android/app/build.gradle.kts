import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
    id("com.google.devtools.ksp")
}

// Release signing material lives in android/keystore.properties (gitignored).
// Without it the release build is simply unsigned, which is fine for debug use.
val keystorePropertiesFile = rootProject.file("keystore.properties")
val keystoreProperties = Properties().apply {
    if (keystorePropertiesFile.exists()) {
        keystorePropertiesFile.inputStream().use { load(it) }
    }
}

android {
    namespace = "com.vumaretail.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.vumaretail.app"
        minSdk = 26
        targetSdk = 36
        versionCode = 5
        versionName = "1.3.0"

        val defaultServer = providers.gradleProperty("vuma.defaultServer")
            .orElse("https://102-68-97-93.sslip.io/vuma")
            .get()
        val defaultDatabase = providers.gradleProperty("vuma.defaultDatabase")
            .orElse("vuma_retail")
            .get()
        buildConfigField("String", "DEFAULT_SERVER", "\"$defaultServer\"")
        buildConfigField("String", "DEFAULT_DATABASE", "\"$defaultDatabase\"")
        manifestPlaceholders["appName"] = "Vuma Retail"
    }

    flavorDimensions += "role"
    productFlavors {
        create("reps") {
            dimension = "role"
            applicationId = "com.vumaretail.reps"
            manifestPlaceholders["appName"] = "Vuma Field"
            buildConfigField("String", "APP_ROLE", "\"reps\"")
        }
        create("dispatch") {
            dimension = "role"
            applicationId = "com.vumaretail.dispatch"
            manifestPlaceholders["appName"] = "Vuma Dispatch"
            buildConfigField("String", "APP_ROLE", "\"dispatch\"")
        }
        create("receiving") {
            dimension = "role"
            applicationId = "com.vumaretail.receiving"
            manifestPlaceholders["appName"] = "Vuma Receiving"
            buildConfigField("String", "APP_ROLE", "\"receiving\"")
        }
        create("picking") {
            dimension = "role"
            applicationId = "com.vumaretail.picking"
            manifestPlaceholders["appName"] = "Vuma Picking"
            buildConfigField("String", "APP_ROLE", "\"picking\"")
        }
        create("office") {
            dimension = "role"
            applicationId = "com.vumaretail.office"
            manifestPlaceholders["appName"] = "Vuma Office"
            buildConfigField("String", "APP_ROLE", "\"office\"")
        }
    }

    signingConfigs {
        if (keystorePropertiesFile.exists()) {
            create("release") {
                storeFile = file(keystoreProperties.getProperty("storeFile"))
                storePassword = keystoreProperties.getProperty("storePassword")
                keyAlias = keystoreProperties.getProperty("keyAlias")
                keyPassword = keystoreProperties.getProperty("keyPassword")
                // Include every APK signature scheme so direct downloads from
                // browsers / file managers install on older and newer Androids.
                enableV1Signing = true
                enableV2Signing = true
                enableV3Signing = true
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
            if (keystorePropertiesFile.exists()) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
        debug {
            applicationIdSuffix = ".debug"
            versionNameSuffix = "-debug"
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    packaging {
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
    }

    lint {
        // lintVital pulls its own artifacts, which stalls release builds in
        // offline environments. Run `./gradlew :app:lint` explicitly instead.
        checkReleaseBuilds = false
        abortOnError = false
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

ksp {
    arg("room.schemaLocation", "$projectDir/schemas")
    arg("room.generateKotlin", "true")
}

dependencies {
    implementation("androidx.core:core-ktx:1.16.0")
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.9.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.0")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.0")

    implementation(platform("androidx.compose:compose-bom:2025.05.01"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    debugImplementation("androidx.compose.ui:ui-tooling")

    implementation("androidx.navigation:navigation-compose:2.9.0")

    implementation("androidx.room:room-runtime:2.7.1")
    implementation("androidx.room:room-ktx:2.7.1")
    ksp("androidx.room:room-compiler:2.7.1")

    implementation("androidx.work:work-runtime-ktx:2.10.1")

    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.8.1")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    implementation("io.coil-kt:coil-compose:2.7.0")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")

    testImplementation("junit:junit:4.13.2")
}
