# Android APK Packaging

This folder is an Android Studio wrapper around the existing Python/web app.

It uses:

- Android WebView for the interface.
- Chaquopy to bundle and run the Python backend inside the APK.
- The existing `nightsky_tool` Python package and catalog files from the project root.

## Build An APK

Before building, you can check that the Python backend starts correctly on your PC:

```powershell
cd "D:\python\NightSky"
python tools\android_smoke_test.py
```

1. Install Android Studio.
2. Open the `android` folder as an Android project.
3. Let Android Studio install/sync the required Gradle, Android SDK, and Chaquopy dependencies.
4. Choose `Build > Build Bundle(s) / APK(s) > Build APK(s)`.
5. Android Studio will show the generated APK location.

The default debug APK should be produced at:

```text
android/app/build/outputs/apk/debug/app-debug.apk
```

Copy that file to your Android phone and open it there. Android will ask you to
allow installing apps from that source.

## Command-Line Build

If Android Studio or the Android SDK is already installed, this may also work from
PowerShell:

```powershell
cd "D:\python\NightSky\android"
.\gradlew.bat assembleDebug
```

This repository does not currently include a Gradle wrapper JAR, so Android Studio
is the most reliable first build path.

## Test Before Copying The APK

In Android Studio you can run the app before exporting/copying the APK:

1. Open `Device Manager`.
2. Create or start an Android emulator.
3. Click the green Run button with the `app` configuration selected.

You can also plug in your phone with USB debugging enabled and click Run. That
installs the debug build directly, which is faster than manually copying the APK.

## Architecture

On startup, the Android app:

1. Starts Python through Chaquopy.
2. Runs the existing local HTTP server at `127.0.0.1:8765`.
3. Opens that local app in an Android WebView.

The app asks for location permission the first time the page requests GPS
(Android runtime permission, bridged to the WebView). If permission is refused, type
the location in the Location field instead.

The APK is still a prototype build. Later, when the motor-control layer exists, we
should add Android runtime permissions and a real Bluetooth/USB/serial driver.
