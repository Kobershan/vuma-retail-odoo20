# Keep room and kotlinx serialization generated code.
-keep class com.vumaretail.app.data.** { *; }
-keepclassmembers class **$$serializer { *; }
-keep,includedescriptorclasses class com.vumaretail.app.**$$serializer { *; }
-keepclasseswithmembers class com.vumaretail.app.** {
    kotlinx.serialization.KSerializer serializer(...);
}
