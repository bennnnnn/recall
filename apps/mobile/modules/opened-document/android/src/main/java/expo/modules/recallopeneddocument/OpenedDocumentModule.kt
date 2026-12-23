package expo.modules.recallopeneddocument

import android.net.Uri
import java.io.File
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/** The most a picked copy may be: attachmentLimits.ts MAX_PICKED_IMAGE_BYTES. Raise both together. */
private const val MAX_PICKED_COPY_BYTES = 64 * 1024 * 1024

/**
 * Hands JS the PDF another app opened or shared in Recall on Android (OpenedDocuments). JS takes
 * the one that launched the app when it starts, and each later one when `onDocument` fires, and
 * says when it has handled a launch's document, so a recreated activity does not hand it again.
 * It also makes the document picker's bounded copy (`copyPickedFileAsync`, pickerCopy.ts).
 */
class OpenedDocumentModule : Module() {
  private val arrival: () -> Unit = { sendEvent("onDocument") }

  override fun definition() = ModuleDefinition {
    Name("RecallOpenedDocument")

    Events("onDocument")

    OnCreate {
      OpenedDocuments.onArrival = arrival
    }

    // A reload builds the next module before this one is destroyed: leave its listener alone.
    OnDestroy {
      if (OpenedDocuments.onArrival === arrival) OpenedDocuments.onArrival = null
    }

    // Off the main thread: the file's name and size are a query to the app that shared it.
    AsyncFunction("takeDocumentAsync") {
      OpenedDocuments.take(appContext.reactContext)
    }

    // Stream from a provider, including pipes with no advertised size. Never
    // trust the provider's filename or expose a partial copy to the composer. The copy keeps
    // the picked name's extension (checked here, ".tmp" otherwise), so an app it is shared to
    // saves it as the type it is.
    AsyncFunction("copyPickedFileAsync") { source: String, limit: Int, extension: String ->
      val context = requireNotNull(appContext.reactContext)
      val uri = Uri.parse(source)
      require(uri.scheme == "content" && limit in 1..MAX_PICKED_COPY_BYTES)
      val suffix = if (Regex("^\\.[A-Za-z0-9]{1,8}$").matches(extension)) extension else ".tmp"
      val dir = File(context.cacheDir, "DocumentPicker").apply { mkdirs() }
      val copy = File.createTempFile("picked-", suffix, dir)
      var complete = false
      try {
        requireNotNull(context.contentResolver.openInputStream(uri)).use { input ->
          copy.outputStream().use { output ->
            val buffer = ByteArray(64 * 1024)
            var remaining = limit
            while (true) {
              val count = input.read(buffer, 0, minOf(buffer.size, remaining + 1))
              if (count < 0) break
              if (count > remaining) return@AsyncFunction null
              check(count > 0)
              output.write(buffer, 0, count)
              remaining -= count
            }
          }
        }
        complete = true
        Uri.fromFile(copy).toString()
      } finally {
        if (!complete) copy.delete()
      }
    }

    AsyncFunction("markLaunchHandledAsync") { launch: String ->
      OpenedDocuments.markLaunchHandled(appContext.reactContext, launch)
    }
  }
}
