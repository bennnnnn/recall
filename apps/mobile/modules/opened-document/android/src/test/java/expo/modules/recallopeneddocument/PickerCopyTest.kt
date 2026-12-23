package expo.modules.recallopeneddocument

import java.io.ByteArrayInputStream
import java.io.IOException
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class PickerCopyTest {
  @get:Rule val folder = TemporaryFolder()
  private val limit = 65539

  @Test fun copiesExactlyTheLimitAcrossChunks() {
    val data = ByteArray(limit) { it.toByte() }
    val file = requireNotNull(copyPickedFile(folder.root, ".pdf", limit) { data.inputStream() })
    assertArrayEquals(data, file.readBytes())
  }

  @Test fun rejectsOneExtraByteAndDeletesThePartialCopy() {
    for (extra in listOf(1, 100)) {
      val input = ByteArrayInputStream(ByteArray(limit + extra))
      assertNull(copyPickedFile(folder.root, ".pdf", limit) { input })
      assertEquals(extra - 1, input.available())
      assertEquals(0, folder.root.listFiles()!!.size)
    }
  }

  @Test fun closesTheProviderAndDeletesThePartialCopyOnFailure() {
    var closed = false
    val input = object : ByteArrayInputStream(ByteArray(limit)) {
      override fun read(b: ByteArray, off: Int, len: Int): Int {
        if (pos > 0) throw IOException("provider stopped")
        return super.read(b, off, len)
      }
      override fun close() { closed = true }
    }
    assertThrows(IOException::class.java) { copyPickedFile(folder.root, ".pdf", limit) { input } }
    assertEquals(true, closed)
    assertEquals(0, folder.root.listFiles()!!.size)
  }
}
