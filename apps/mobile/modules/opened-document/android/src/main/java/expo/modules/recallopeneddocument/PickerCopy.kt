package expo.modules.recallopeneddocument

import java.io.File
import java.io.InputStream

/** A provider may omit or understate the size. Read at most one byte past the limit. */
internal fun copyPickedFile(dir: File, suffix: String, limit: Int, open: () -> InputStream): File? {
  val copy = File.createTempFile("picked-", suffix, dir)
  var complete = false
  try {
    open().use { input ->
      copy.outputStream().use { output ->
        val buffer = ByteArray(64 * 1024)
        var remaining = limit
        while (true) {
          val count = input.read(buffer, 0, minOf(buffer.size, remaining + 1))
          if (count < 0) break
          if (count > remaining) return null
          check(count > 0)
          output.write(buffer, 0, count)
          remaining -= count
        }
      }
    }
    complete = true
    return copy
  } finally {
    if (!complete) copy.delete()
  }
}
