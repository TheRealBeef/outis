# kotlinx.serialization
-keepattributes *Annotation*, InnerClasses
-dontnote kotlinx.serialization.AnnotationsKt
-keepclassmembers class kotlinx.serialization.json.** { *** Companion; }
-keepclasseswithmembers class kotlinx.serialization.json.** { kotlinx.serialization.KSerializer serializer(...); }
-keep,includedescriptorclasses class dev.outis.app.**$$serializer { *; }
-keepclassmembers class dev.outis.app.** { *** Companion; }
-keepclasseswithmembers class dev.outis.app.** { kotlinx.serialization.KSerializer serializer(...); }

# Ktor / OkHttp optional deps
-dontwarn org.slf4j.**
-dontwarn java.lang.management.**
-dontwarn org.bouncycastle.**
-dontwarn org.conscrypt.**
-dontwarn org.openjsse.**
