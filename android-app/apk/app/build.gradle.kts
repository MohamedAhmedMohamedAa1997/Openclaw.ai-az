plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

import java.net.URI

// Build-time secrets: read at BUILD time only, never printed/logged.
// tunnel_url.txt -> BuildConfig.BRIDGE_URL ; bridge/token.txt -> BuildConfig.BRIDGE_TOKEN
val tunnelFile = rootProject.file("../tunnel_url.txt")
val tokenFile = rootProject.file("../bridge/token.txt")
if (!tunnelFile.exists()) throw GradleException("Missing tunnel_url.txt — tunnel worker has not written it yet")
if (!tokenFile.exists()) throw GradleException("Missing bridge/token.txt")
val bridgeUrl = tunnelFile.readText(Charsets.UTF_8).trim().trimEnd('/')
val bridgeToken = tokenFile.readText(Charsets.UTF_8).trim()
if (!bridgeUrl.startsWith("https://")) throw GradleException("BRIDGE_URL must be https")
if (bridgeToken.isEmpty()) throw GradleException("Empty bridge token")
val bridgeHost = URI(bridgeUrl).host ?: throw GradleException("Cannot parse host from BRIDGE_URL")

android {
    namespace = "com.museclaw.app"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.museclaw.app"
        minSdk = 26
        targetSdk = 34
        versionCode = 17
        versionName = "1.2.5"
        ndk {
            abiFilters += "arm64-v8a"
        }
        buildConfigField("String", "BRIDGE_URL", "\"$bridgeUrl\"")
        buildConfigField("String", "BRIDGE_HOST", "\"$bridgeHost\"")
        buildConfigField("String", "BRIDGE_TOKEN", "\"$bridgeToken\"")
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            isShrinkResources = false
            signingConfig = signingConfigs.getByName("debug")
        }
        debug {
            // debug signing (default debug keystore) — sideloadable
        }
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }

    splits {
        abi {
            isEnable = true
            reset()
            include("arm64-v8a")
            isUniversalApk = false
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
    implementation("androidx.core:core-splashscreen:1.0.1")
    implementation("com.google.android.material:material:1.12.0")
}
