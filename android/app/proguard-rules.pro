# ProGuard rules for Goalcheck
# Add project specific ProGuard rules here.
# You can control the set of applied configuration files using the
# proguardFiles setting in build.gradle.

# Keep the WebView JavaScript interface if any
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}

# Keep BuildConfig
-keep class com.baynora.goalcheck.BuildConfig { *; }

# Keep R classes
-keep class com.baynora.goalcheck.R { *; }
-keep class com.baynora.goalcheck.R$* { *; }

# WebView related
-keepclassmembers class * extends android.webkit.WebViewClient {
    public <methods>;
}
-keepclassmembers class * extends android.webkit.WebChromeClient {
    public <methods>;
}

# Keep MainActivity
-keep class com.baynora.goalcheck.MainActivity { *; }

# Keep any serializable classes
-keepclassmembers class * implements java.io.Serializable {
    static final long serialVersionUID;
    private static final java.io.ObjectStreamField[] serialPersistentFields;
    private void writeObject(java.io.ObjectOutputStream);
    private void readObject(java.io.ObjectInputStream);
    java.lang.Object writeReplace();
    java.lang.Object readResolve();
}