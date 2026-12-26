# Keep LiveKit & WebRTC classes intact
-keep class io.livekit.** { *; }
-keep class livekit.org.webrtc.** { *; }

# Keep OkHttp / Okio / Retrofit / JSON reflection paths safe
-dontwarn okhttp3.**
-dontwarn okio.**
-dontwarn javax.annotation.**
-dontwarn org.conscrypt.**
-dontwarn org.bouncycastle.**
-dontwarn org.openjsse.**

-keep class okhttp3.** { *; }
-keep class okio.** { *; }
-keepattributes Signature, InnerClasses, EnclosingMethod, *Annotation*

# Keep Nova data classes, app controllers, verification engines, and Accessibility service entrypoints
-keep class com.nova.assistant.service.** { *; }
-keep class com.nova.assistant.data.** { *; }
-keep class com.nova.assistant.verification.** { *; }
-keep class com.nova.assistant.apps.** { *; }
-keep class com.nova.assistant.safety.** { *; }

# Keep Vosk & JNA native bindings intact
-keep class org.vosk.** { *; }
-keep class com.sun.jna.** { *; }
-dontwarn com.sun.jna.**
-dontwarn java.awt.**

# Keep AndroidX Credential Manager & Google Identity classes
-keep class androidx.credentials.** { *; }
-keep class androidx.credentials.playservices.** { *; }
-keep class com.google.android.libraries.identity.googleid.** { *; }
-keep class com.google.android.gms.auth.** { *; }
-keep class com.google.android.gms.identity.** { *; }
-keep public class com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption { public *; }
-keep public class com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption$Builder { public *; }
-keep public class com.google.android.libraries.identity.googleid.GetGoogleIdOption { public *; }
-keep public class com.google.android.libraries.identity.googleid.GetGoogleIdOption$Builder { public *; }
-keep public class com.google.android.libraries.identity.googleid.GoogleIdTokenCredential { public *; }
