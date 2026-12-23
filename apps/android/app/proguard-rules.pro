# TeacherCopilot-AI Android R8/ProGuard Compatibility Rules
-keep class com.teachercopilot.sync.** { *; }
-keep class com.teachercopilot.app.** { *; }
-dontwarn kotlin.jvm.functions.**
-keepattributes *Annotation*,Signature,InnerClasses,EnclosingMethod
