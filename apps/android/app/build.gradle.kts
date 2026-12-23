import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

val releaseProps = Properties().apply {
    val f = rootProject.file("release.properties")
    if (f.exists()) {
        f.inputStream().use { load(it) }
    }
}

val devApiBaseUrl: String = (
    project.findProperty("TC_DEV_API_BASE_URL")?.toString()
        ?: System.getenv("TC_DEV_API_BASE_URL")
        ?: ""
).trim().replace("\"", "\\\"")

val prodApiBaseUrl: String = (
    project.findProperty("TC_PROD_API_BASE_URL")?.toString()
        ?: System.getenv("TC_PROD_API_BASE_URL")
        ?: releaseProps.getProperty("TC_PROD_API_BASE_URL")
        ?: ""
).trim().replace("\"", "\\\"")

val releaseStoreFilePath: String = (
    project.findProperty("TC_RELEASE_STORE_FILE")?.toString()
        ?: System.getenv("TC_RELEASE_STORE_FILE")
        ?: releaseProps.getProperty("TC_RELEASE_STORE_FILE")
        ?: ""
).trim()
val releaseStorePassword: String = (
    project.findProperty("TC_RELEASE_STORE_PASSWORD")?.toString()
        ?: System.getenv("TC_RELEASE_STORE_PASSWORD")
        ?: releaseProps.getProperty("TC_RELEASE_STORE_PASSWORD")
        ?: ""
).trim()
val releaseKeyAlias: String = (
    project.findProperty("TC_RELEASE_KEY_ALIAS")?.toString()
        ?: System.getenv("TC_RELEASE_KEY_ALIAS")
        ?: releaseProps.getProperty("TC_RELEASE_KEY_ALIAS")
        ?: ""
).trim()
val releaseKeyPassword: String = (
    project.findProperty("TC_RELEASE_KEY_PASSWORD")?.toString()
        ?: System.getenv("TC_RELEASE_KEY_PASSWORD")
        ?: releaseProps.getProperty("TC_RELEASE_KEY_PASSWORD")
        ?: ""
).trim()
val resolvedReleaseStoreFile = if (releaseStoreFilePath.isNotEmpty()) rootProject.file(releaseStoreFilePath) else null
val hasReleaseSigning = resolvedReleaseStoreFile != null &&
    resolvedReleaseStoreFile.exists() &&
    releaseStorePassword.isNotEmpty() &&
    releaseKeyAlias.isNotEmpty() &&
    releaseKeyPassword.isNotEmpty()

android {
    namespace = "com.teachercopilot.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.teachercopilot.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
    }

    signingConfigs {
        if (hasReleaseSigning) {
            create("release") {
                storeFile = resolvedReleaseStoreFile
                storePassword = releaseStorePassword
                keyAlias = releaseKeyAlias
                keyPassword = releaseKeyPassword
            }
        }
    }

    buildTypes {
        debug {
            // Debug 包默认不写死任何服务器地址，可选通过 -PTC_DEV_API_BASE_URL 注入测试机局域网 IP
            buildConfigField("String", "API_BASE_URL", "\"$devApiBaseUrl\"")
            buildConfigField("Boolean", "ALLOW_SERVER_URL_OVERRIDE", "true")
        }
        release {
            // Release 包自动合入 release.properties / 环境变量配置的正式域名与可选签名密钥
            buildConfigField("String", "API_BASE_URL", "\"$prodApiBaseUrl\"")
            buildConfigField("Boolean", "ALLOW_SERVER_URL_OVERRIDE", "false")
            if (hasReleaseSigning) {
                signingConfig = signingConfigs.getByName("release")
            }
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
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
    lint {
        checkReleaseBuilds = false
        abortOnError = false
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2025.02.00"))
    implementation("androidx.activity:activity-compose:1.10.0")
    implementation("androidx.core:core-splashscreen:1.0.1")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.navigation:navigation-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.work:work-runtime-ktx:2.10.0")
    implementation("com.airbnb.android:lottie-compose:6.6.2")
    implementation("androidx.camera:camera-core:1.4.2")
    implementation("androidx.camera:camera-camera2:1.4.2")
    implementation("androidx.camera:camera-lifecycle:1.4.2")
    implementation("androidx.camera:camera-view:1.4.2")
    implementation("com.google.zxing:core:3.5.3")
    implementation(project(":core:designsystem"))
    implementation(project(":sync"))
    testImplementation("junit:junit:4.13.2")
}
